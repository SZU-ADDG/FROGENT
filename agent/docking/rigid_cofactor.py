from dataclasses import dataclass, replace
from importlib import import_module
from pathlib import Path

from agent.core.contracts import ArtifactRef
from agent.docking.docking_local import VinaPreparedInput, contained_file
from agent.docking.docking_preparation import PreparationProvenance
from agent.docking.docking_types import DockingInput
from agent.docking.rigid_cofactor_pdbqt import (
    FORBIDDEN_PDBQT_TOKENS,
    _context_records,
    _find_residue,
    _has_pdbqt_residue,
    _heavy_atoms,
    _load_and_validate,
    _merge_receptor_pdbqt,
    _parse_residue_identity,
    _polymer_coordinates,
    _prepare_rigid_pdbqt,
    _selected_polymer_artifact,
    _selector_removals,
    _validate_pdbqt_heavy_atoms,
)

__all__ = [
    "RigidCofactorIdentity",
    "RigidCofactorSpec",
    "RigidCofactorInputPreparer",
    "_find_residue",
    "_parse_residue_identity",
]


@dataclass(frozen=True, slots=True)
class RigidCofactorIdentity:
    component_id: str
    canonical_isomeric_smiles: str
    inchikey: str
    formal_charge: int
    heavy_atom_names: tuple[str, ...]

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (
                self.component_id, self.canonical_isomeric_smiles, self.inchikey)):
            raise ValueError("rigid cofactor chemical identity is incomplete")
        if (isinstance(self.formal_charge, bool)
                or not isinstance(self.formal_charge, int)):
            raise ValueError("rigid cofactor formal charge must be an integer")
        if (not self.heavy_atom_names
                or any(not name.strip() for name in self.heavy_atom_names)
                or len(set(self.heavy_atom_names)) != len(self.heavy_atom_names)):
            raise ValueError("rigid cofactor heavy atom names must be non-empty and unique")


@dataclass(frozen=True, slots=True)
class RigidCofactorSpec:
    sdf_artifact: ArtifactRef
    expected_identity: RigidCofactorIdentity
    residue_identity: str
    target_artifact: ArtifactRef

    def __post_init__(self) -> None:
        component, _, _, _ = _parse_residue_identity(self.residue_identity)
        if component != self.expected_identity.component_id:
            raise ValueError("cofactor component and residue identity differ")


@dataclass(frozen=True, slots=True)
class RigidCofactorInputPreparer:
    base_preparer: object
    cofactors: tuple[RigidCofactorSpec, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "cofactors", tuple(self.cofactors))
        root = getattr(self.base_preparer, "root", None)
        if not isinstance(root, Path) or not root.is_absolute():
            raise ValueError("rigid cofactor wrapper requires a rooted base preparer")
        if not self.cofactors or len({item.residue_identity for item in self.cofactors}) \
                != len(self.cofactors):
            raise ValueError("rigid cofactor specifications must be non-empty and unique")

    def prepare(self, value: DockingInput) -> VinaPreparedInput:
        root = self.base_preparer.root.resolve(strict=True)
        for spec in self.cofactors:
            if spec.target_artifact != value.target.structure_artifact:
                raise ValueError("rigid cofactor target artifact lineage mismatch")

        # 仅在执行准备时加载科学计算库，依赖缺失时不生成中间文件。
        gemmi = import_module("gemmi")
        meeko = import_module("meeko")
        chem = import_module("rdkit.Chem")
        rd_base = import_module("rdkit.rdBase")
        prepared = self.base_preparer.prepare(value)
        receptor_path = contained_file(root, prepared.receptor)
        output_dir = prepared.output_directory.resolve(strict=True)
        output_dir.relative_to(root)
        selected_pdb = _selected_polymer_artifact(prepared)
        selected_path = contained_file(root, selected_pdb)
        target_path = contained_file(root, value.target.structure_artifact)
        source_structure = gemmi.read_structure(str(target_path))
        selected_structure = gemmi.read_structure(str(selected_path))
        if len(source_structure) != 1 or len(selected_structure) != 1:
            raise ValueError("rigid cofactor preparation requires single-model coordinates")
        source_polymer = _polymer_coordinates(source_structure, value.pocket.chain)
        selected_polymer = _polymer_coordinates(selected_structure, value.pocket.chain)
        if source_polymer != selected_polymer:
            raise ValueError("base receptor selection changed polymer heavy coordinates")

        receptor_text = receptor_path.read_text(encoding="ascii")
        context_lines = [line for line in selected_path.read_text(encoding="ascii").splitlines()
                         if line[:6].strip() not in {"END", "TER"}]
        cofactor_records: list[str] = []
        atom_count = 0
        next_serial = max((int(line[6:11]) for line in context_lines
                           if line.startswith(("ATOM", "HETATM"))), default=0) + 1
        for spec in self.cofactors:
            residue = _find_residue(source_structure, spec.residue_identity)
            if spec.residue_identity not in _selector_removals(prepared):
                raise ValueError("base selector did not explicitly remove native cofactor")
            if _has_pdbqt_residue(receptor_text, spec.residue_identity):
                raise ValueError("base prepared receptor already contains native cofactor")
            molecule, heavy_atoms = _load_and_validate(
                spec, residue, contained_file(root, spec.sdf_artifact), chem=chem)
            component_records, pdbqt_atoms = _prepare_rigid_pdbqt(
                molecule, heavy_atoms, spec, chem=chem, meeko=meeko)
            _validate_pdbqt_heavy_atoms(pdbqt_atoms, heavy_atoms, spec)
            cofactor_records.extend(component_records)
            atom_count += len(heavy_atoms)
            records = _context_records(heavy_atoms, spec, next_serial)
            context_lines.extend(records)
            next_serial += len(records)

        context_lines.extend(("TER", "END"))
        context_path = output_dir / "receptor-with-rigid-cofactor.pdb"
        receptor_out = output_dir / "receptor-with-rigid-cofactor.pdbqt"
        _require_new_output(root, context_path)
        _require_new_output(root, receptor_out)
        context_text = "\n".join(context_lines) + "\n"
        _write_new(context_path, context_text.encode("ascii"))
        context_structure = gemmi.read_structure(str(context_path))
        if _polymer_coordinates(context_structure, value.pocket.chain) != source_polymer:
            raise ValueError("merged context PDB changed source polymer heavy coordinates")
        _validate_context_cofactors(context_structure, source_structure, self.cofactors)

        merged_pdbqt = _merge_receptor_pdbqt(receptor_text, cofactor_records)
        _write_new(receptor_out, merged_pdbqt.encode("ascii"))
        _validate_merged_pdbqt(receptor_out, self.cofactors)

        context_ref = _artifact(f"{prepared.run_id}-rigid-cofactor-context", context_path,
                                 "chemical/x-pdb")
        receptor_ref = _artifact(f"{prepared.run_id}-rigid-cofactor-receptor", receptor_out,
                                 "chemical/x-pdbqt")
        sources = (value.target.structure_artifact,
                   *(item.sdf_artifact for item in self.cofactors), selected_pdb)
        provenance = PreparationProvenance(
            "frogent-rigid-cofactor", f"meeko-{meeko.__version__};rdkit-{rd_base.rdkitVersion}",
            sources, (context_ref, receptor_ref),
            ("rdkit-add-polar-hydrogens", "meeko-rigidify-all-bonds",
             "merge-rigid-pdbqt-atoms"),
            "restore_native_rigid_cofactor", False, moved_record_count=atom_count,
            details=("redox_scope=deposited CCD NAD/NAD+; the paper reports NADH; no redox conversion",
                     "protonation_scope=CCD atom charges and protonation encoded in the supplied SDF",
                     f"cofactors={len(self.cofactors)}",
                     f"heavy_atoms={atom_count}",
                     "cofactor conformations are rigid during Vina scoring"))
        return replace(prepared, receptor=receptor_ref,
                       preparation_provenance=(*prepared.preparation_provenance,
                                               provenance))


def _context_cofactors_match(structure, source,
                             specs: tuple[RigidCofactorSpec, ...]) -> bool:
    for spec in specs:
        residue = _find_residue(structure, spec.residue_identity)
        source_residue = _find_residue(source, spec.residue_identity)
        if _heavy_atoms(residue) != _heavy_atoms(source_residue):
            return False
    return True


def _validate_context_cofactors(structure, source,
                                specs: tuple[RigidCofactorSpec, ...]) -> None:
    if not _context_cofactors_match(structure, source, specs):
        raise ValueError("merged context PDB does not retain native cofactor identities")


def _validate_merged_pdbqt(path: Path, specs: tuple[RigidCofactorSpec, ...]) -> None:
    text = path.read_text(encoding="ascii")
    if any(line.split(maxsplit=1)[0] in FORBIDDEN_PDBQT_TOKENS
           for line in text.splitlines() if line.strip()):
        raise ValueError("merged receptor contains ligand torsion-tree records")
    if not any(line.startswith(("ATOM", "HETATM")) for line in text.splitlines()):
        raise ValueError("merged receptor PDBQT has no atoms")
    for spec in specs:
        if not _has_pdbqt_residue(text, spec.residue_identity):
            raise ValueError("merged receptor PDBQT omits its native cofactor")


def _require_new_output(root: Path, path: Path) -> None:
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"rigid cofactor output already exists: {path.name}")
    path.parent.resolve(strict=True).relative_to(root)


def _write_new(path: Path, raw: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(raw)


def _artifact(identity: str, path: Path, media_type: str) -> ArtifactRef:
    return ArtifactRef(identity, path.name, media_type, str(path.resolve(strict=True)))
