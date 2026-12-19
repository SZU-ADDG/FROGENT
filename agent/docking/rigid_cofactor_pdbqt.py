import math
import re
from pathlib import Path

import gemmi
import meeko
from meeko import MoleculePreparation, PDBQTWriterLegacy
from rdkit import Chem

from agent.core.contracts import ArtifactRef
from agent.docking.docking_local import VinaPreparedInput

FORBIDDEN_PDBQT_TOKENS = {"ROOT", "ENDROOT", "BRANCH", "ENDBRANCH", "TORSDOF"}


def _parse_residue_identity(identity: str) -> tuple[str, str, int, str]:
    match = re.fullmatch(r"([A-Za-z0-9]{1,3}):([A-Za-z0-9]):(-?\d+)([A-Za-z]?)", identity)
    if not match:
        raise ValueError("rigid cofactor auth residue identity is malformed")
    return match.group(1), match.group(2), int(match.group(3)), match.group(4)


def _selected_polymer_artifact(prepared: VinaPreparedInput) -> ArtifactRef:
    selected = [artifact for item in prepared.preparation_provenance
                if item.tool == "frogent-receptor-selector"
                for artifact in item.output_artifacts if artifact.media_type == "chemical/x-pdb"]
    if len(selected) != 1:
        raise ValueError("base preparation lacks one selected polymer PDB artifact")
    return selected[0]


def _selector_removals(prepared: VinaPreparedInput) -> set[str]:
    values = set()
    for item in prepared.preparation_provenance:
        if item.tool != "frogent-receptor-selector":
            continue
        for detail in item.details:
            match = re.fullmatch(r"removed:(?:configured_component|reference_ligand):(.+)=\d+",
                                 detail)
            if match:
                values.add(match.group(1))
    return values


def _find_residue(structure: gemmi.Structure, identity: str) -> gemmi.Residue:
    component, chain_name, number, insertion_code = _parse_residue_identity(identity)
    found = [residue for chain in structure[0] if chain.name == chain_name
             for residue in chain if residue.name == component and residue.seqid.num == number
             and residue.seqid.icode.strip() == insertion_code]
    if len(found) != 1:
        raise ValueError(f"native cofactor residue must resolve exactly once: {identity}")
    residue = found[0]
    atoms = [atom for atom in residue if atom.altloc not in {"\x00", " "}]
    if atoms:
        raise ValueError("native cofactor alternate locations are ambiguous")
    return residue


def _heavy_atoms(residue: gemmi.Residue) -> dict[str, tuple[str, tuple[float, float, float]]]:
    values = {}
    for atom in residue:
        element = atom.element.name.upper()
        if element in {"H", "D"}:
            continue
        name = atom.name.strip()
        if not name or name in values:
            raise ValueError("native cofactor heavy atom names are ambiguous")
        position = atom.pos
        values[name] = (element, (float(position.x), float(position.y), float(position.z)))
    return values


def _load_and_validate(spec, residue: gemmi.Residue,
                       path: Path) -> tuple[Chem.Mol, dict[str, tuple[str, tuple[float, float, float]]]]:
    supplier = Chem.SDMolSupplier(str(path), sanitize=True, removeHs=False)
    molecules = [molecule for molecule in supplier if molecule is not None]
    if len(molecules) != 1:
        raise ValueError("cofactor SDF must contain exactly one readable molecule")
    molecule = molecules[0]
    if molecule.GetNumConformers() != 1:
        raise ValueError("cofactor SDF must contain one deposited-coordinate conformer")
    identity = spec.expected_identity
    smiles = Chem.MolToSmiles(molecule, canonical=True, isomericSmiles=True)
    inchikey = Chem.MolToInchiKey(molecule)
    formal_charge = sum(atom.GetFormalCharge() for atom in molecule.GetAtoms())
    if (identity.component_id != residue.name or smiles != identity.canonical_isomeric_smiles
            or inchikey != identity.inchikey or formal_charge != identity.formal_charge
            or molecule.GetNumHeavyAtoms() != len(identity.heavy_atom_names)):
        raise ValueError("cofactor SDF exact chemical identity mismatch")

    target_atoms = _heavy_atoms(residue)
    if tuple(sorted(target_atoms)) != tuple(sorted(identity.heavy_atom_names)):
        raise ValueError("native cofactor heavy atom names differ from expected identity")
    coordinates = molecule.GetConformer().GetPositions()
    unmatched = dict(target_atoms)
    for atom in molecule.GetAtoms():
        if atom.GetAtomicNum() == 1:
            continue
        point = tuple(float(value) for value in coordinates[atom.GetIdx()])
        candidates = [name for name, (element, xyz) in unmatched.items()
                      if element == atom.GetSymbol().upper()
                      and all(math.isclose(a, b, abs_tol=0.0011, rel_tol=0)
                              for a, b in zip(point, xyz))]
        if len(candidates) != 1:
            raise ValueError("cofactor SDF heavy coordinates do not match deposited residue")
        del unmatched[candidates[0]]
    if unmatched:
        raise ValueError("cofactor SDF omits deposited heavy atoms")
    return molecule, {name: target_atoms[name] for name in identity.heavy_atom_names}


def _set_pdb_info(atom: Chem.Atom, name: str, spec, serial: int) -> None:
    component, chain, number, _ = _parse_residue_identity(spec.residue_identity)
    info = Chem.AtomPDBResidueInfo()
    info.SetName(f" {name:<3}"[:4])
    info.SetResidueName(component)
    info.SetChainId(chain)
    info.SetResidueNumber(number)
    info.SetIsHeteroAtom(True)
    info.SetSerialNumber(serial)
    atom.SetMonomerInfo(info)


def _prepare_rigid_pdbqt(molecule: Chem.Mol,
                         heavy_atoms: dict[str, tuple[str, tuple[float, float, float]]],
                         spec) -> tuple[list[str], list[str]]:
    mol = Chem.Mol(molecule)
    coordinates = mol.GetConformer().GetPositions()
    remaining = dict(heavy_atoms)
    for atom in mol.GetAtoms():
        if atom.GetAtomicNum() == 1:
            continue
        point = tuple(float(value) for value in coordinates[atom.GetIdx()])
        candidates = [name for name, (element, xyz) in remaining.items()
                      if element == atom.GetSymbol().upper()
                      and all(math.isclose(a, b, abs_tol=0.0011, rel_tol=0)
                              for a, b in zip(point, xyz))]
        if len(candidates) != 1:
            raise ValueError("cofactor atom-name mapping is ambiguous")
        name = candidates[0]
        _set_pdb_info(atom, name, spec, atom.GetIdx() + 1)
        del remaining[name]
    if remaining:
        raise ValueError("cofactor heavy atom mapping is incomplete")
    mol = Chem.AddHs(mol, addCoords=True)
    for atom in mol.GetAtoms():
        if atom.GetPDBResidueInfo() is None:
            _set_pdb_info(atom, f"H{atom.GetIdx() % 1000:03d}", spec, atom.GetIdx() + 1)
    preparation = MoleculePreparation(
        rigidify_bonds_smarts=["[*]~[*]"], rigidify_bonds_indices=[(0, 1)])
    setup = preparation.prepare(mol)[0]
    pdbqt, success, error = PDBQTWriterLegacy.write_string(setup, remove_smiles=True)
    if not success:
        raise ValueError(f"Meeko rigid cofactor preparation failed: {error}")
    lines = [line for line in pdbqt.splitlines() if line.strip()]
    if (sum(line == "ROOT" for line in lines) != 1
            or sum(line == "ENDROOT" for line in lines) != 1
            or sum(line == "TORSDOF 0" for line in lines) != 1
            or any(line.startswith(("BRANCH", "ENDBRANCH", "TORSDOF "))
                   and line != "TORSDOF 0" for line in lines)):
        raise ValueError("Meeko did not prepare the cofactor as one rigid body")
    records = [line for line in lines if line.startswith(("ATOM", "HETATM"))]
    return records, records


def _validate_pdbqt_heavy_atoms(records: list[str],
                                heavy_atoms: dict[str, tuple[str, tuple[float, float, float]]],
                                spec) -> None:
    component, chain, number, _ = _parse_residue_identity(spec.residue_identity)
    found = {}
    for line in records:
        if (line[17:20].strip(), line[21].strip(), line[22:26].strip()) != (
                component, chain, str(number)):
            continue
        name = line[12:16].strip()
        if name not in heavy_atoms:
            continue
        if name in found:
            raise ValueError("Meeko duplicated a rigid cofactor heavy atom")
        found[name] = tuple(float(line[start:end]) for start, end in
                            ((30, 38), (38, 46), (46, 54)))
    if set(found) != set(heavy_atoms):
        raise ValueError("Meeko rigid cofactor output changed heavy atom names")
    for name, (_, xyz) in heavy_atoms.items():
        if any(not math.isclose(a, b, abs_tol=0.0011, rel_tol=0)
               for a, b in zip(found[name], xyz)):
            raise ValueError("Meeko moved a deposited cofactor heavy atom")


def _context_records(heavy_atoms, spec, first_serial: int) -> list[str]:
    component, chain, number, insertion = _parse_residue_identity(spec.residue_identity)
    records = []
    for serial, (name, (element, xyz)) in enumerate(heavy_atoms.items(), start=first_serial):
        atom_name = f" {name:<3}"[:4]
        x, y, z = xyz
        records.append(
            f"HETATM{serial:5d} {atom_name} {component:>3s} {chain}{number:4d}{insertion:1s}   "
            f"{x:8.3f}{y:8.3f}{z:8.3f}{1.0:6.2f}{0.0:6.2f}          {element:>2s}  ")
    return records


def _polymer_coordinates(structure: gemmi.Structure, selected_chain: str):
    if len(structure) != 1:
        raise ValueError("polymer coordinate validation requires one model")
    values = {}
    for chain in structure[0]:
        if chain.name != selected_chain:
            continue
        for residue in chain:
            if residue.het_flag != "A":
                continue
            for atom in residue:
                if atom.element.name.upper() in {"H", "D"}:
                    continue
                key = (chain.name, residue.name, residue.seqid.num,
                       residue.seqid.icode.strip(), atom.name.strip())
                if key in values:
                    raise ValueError("polymer heavy atom identity is duplicated")
                values[key] = (float(atom.pos.x), float(atom.pos.y), float(atom.pos.z))
    return values


def _has_pdbqt_residue(text: str, identity: str) -> bool:
    component, chain, number, _ = _parse_residue_identity(identity)
    return any(line.startswith(("ATOM", "HETATM"))
               and (line[17:20].strip(), line[21].strip(), line[22:26].strip())
               == (component, chain, str(number)) for line in text.splitlines())


def _merge_receptor_pdbqt(base_text: str, cofactor_records: list[str]) -> str:
    lines = []
    serial = 0
    for line in base_text.splitlines():
        if line[:6].strip() in {"END", "TER"}:
            continue
        if line.split(maxsplit=1)[0] in FORBIDDEN_PDBQT_TOKENS:
            raise ValueError("base receptor PDBQT is not a rigid receptor")
        if line.startswith(("ATOM", "HETATM")):
            serial += 1
            line = line[:6] + f"{serial:5d}" + line[11:]
        lines.append(line)
    for line in cofactor_records:
        serial += 1
        lines.append(line[:6] + f"{serial:5d}" + line[11:])
    lines.append("END")
    return "\n".join(lines) + "\n"
