import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

HAS_RIGID_COFACTOR_DEPS = all(find_spec(name) is not None for name in ("gemmi", "meeko", "rdkit"))
if HAS_RIGID_COFACTOR_DEPS:
    import gemmi
    import meeko
    from rdkit import Chem

from agent.core.contracts import ArtifactRef  # noqa: E402
from agent.docking.docking_conformer import RDKitConformerBuilder  # noqa: E402
from agent.docking.docking_types import (  # noqa: E402
    DockingConfig, DockingInput, PocketBinding, VerifiedTargetIdentity,
)
from agent.docking.dynamic_receptor import ReceptorComponentPolicy  # noqa: E402
from agent.docking.dynamic_vina import DynamicVinaConfig, DynamicVinaInputPreparer  # noqa: E402
from agent.docking.pocket_geometry import PocketGeometry  # noqa: E402
from agent.docking.rigid_cofactor import (  # noqa: E402
    RigidCofactorIdentity, RigidCofactorInputPreparer, RigidCofactorSpec, _find_residue,
)
from agent.molecular.molecular_binding import MolecularInputBinding  # noqa: E402


CASE = ROOT / "runtime/long_horizon/cartilage-wish-20261215"
STRUCTURE = CASE / "structures/9PFL/9PFL-chain-A.pdb"
BINDING_PATH = CASE / "structures/9PFL/binding.json"
POCKET_PATH = CASE / "pockets/9PFL/pockets/9PFL-HPGD.json"
NAD_SDF = CASE / "structures/9PFL/NAD-native.sdf"
VINA_BIN = ROOT / "runtime/tools/vina/1.2.7/vina"
VENV = CASE.parent / "brd4-bd1-20261214/venv"
HAS_LOCAL_TOOLS = (
    STRUCTURE.is_file()
    and BINDING_PATH.is_file()
    and NAD_SDF.is_file()
    and VINA_BIN.is_file()
    and (VENV / "bin/mk_prepare_ligand.py").is_file()
    and (VENV / "bin/mk_prepare_receptor.py").is_file()
)


class RigidCofactorImportTests(unittest.TestCase):
    def test_adapter_imports_without_scientific_packages(self):
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from agent.docking.rigid_cofactor import RigidCofactorInputPreparer; "
            "assert {'gemmi', 'meeko', 'rdkit'}.isdisjoint(sys.modules)"
        )
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, str(ROOT)], check=True)


@unittest.skipUnless(
    HAS_RIGID_COFACTOR_DEPS and STRUCTURE.is_file() and BINDING_PATH.is_file() and NAD_SDF.is_file(),
    "requires optional gemmi/meeko/rdkit packages and 9PFL structure fixtures",
)
class RigidCofactorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binding = json.loads(BINDING_PATH.read_text(encoding="utf-8"))
        cls.structure = gemmi.read_structure(str(STRUCTURE))
        cls.nad = _find_residue(cls.structure, "NAD:A:302")
        cls.heavy_atom_names = tuple(sorted(
            atom.name.strip() for atom in cls.nad
            if atom.element.name.upper() not in {"H", "D"}))
        cls.target_artifact = replace(
            ArtifactRef(**cls.binding["target"]["structure_artifact"]),
            uri=str(STRUCTURE.resolve(strict=True)),
        )
        cls.nad_artifact = ArtifactRef(
            "9PFL-NAD-A-302", NAD_SDF.name, "chemical/x-mdl-sdfile", str(NAD_SDF.resolve()))
        cls.identity = RigidCofactorIdentity(
            "NAD", cls.binding["cofactor_smiles"], cls.binding["cofactor_inchikey"],
            cls.binding["cofactor_formal_charge"], cls.heavy_atom_names)

    @unittest.skipUnless(HAS_LOCAL_TOOLS, "requires local Vina 1.2.7 and Meeko receptor/ligand binaries")
    def test_real_9pfl_nad_restores_as_rigid_vina_receptor(self):
        molecule = Chem.MolFromMolFile(str(NAD_SDF), sanitize=True, removeHs=False)
        self.assertIsNotNone(molecule)
        self.assertEqual(molecule.GetNumHeavyAtoms(), 44)
        self.assertEqual(Chem.MolToInchiKey(molecule), "BAWFJGJZGIEFAR-NNYOXOHSSA-N")
        self.assertEqual(sum(atom.GetFormalCharge() for atom in molecule.GetAtoms()), 0)
        self.assertEqual(sorted(atom.GetFormalCharge() for atom in molecule.GetAtoms()
                                if atom.GetFormalCharge()), [-1, 1])
        self.assertEqual(len(self.heavy_atom_names), 44)

        with tempfile.TemporaryDirectory(prefix="rigid-cofactor-", dir=CASE) as raw:
            run_ids = iter(("case-base-0001", "case-wrap-0001"))
            base = _base_preparer(Path(raw), run_id_factory=lambda: next(run_ids))
            value = _docking_input(self.target_artifact)
            original = base.prepare(value)
            original_receptor_path = Path(original.receptor.uri)
            original_receptor = original_receptor_path.read_bytes()

            result = RigidCofactorInputPreparer(
                base, (self._spec(self.target_artifact),)).prepare(value)

            self.assertIsNot(result, original)
            self.assertNotEqual(result.receptor, original.receptor)
            self.assertEqual(original_receptor_path.read_bytes(), original_receptor)
            self.assertTrue(Path(result.receptor.uri).is_file())
            text = Path(result.receptor.uri).read_text(encoding="ascii")
            forbidden = {"ROOT", "ENDROOT", "BRANCH", "ENDBRANCH", "TORSDOF"}
            self.assertFalse(any(line.split(maxsplit=1)[0] in forbidden
                                 for line in text.splitlines() if line.strip()))
            cofactor_lines = [line for line in text.splitlines()
                              if line.startswith(("ATOM", "HETATM"))
                              and line[17:20].strip() == "NAD"
                              and line[21].strip() == "A"
                              and line[22:26].strip() == "302"]
            self.assertEqual({line[12:16].strip() for line in cofactor_lines
                              if line[12:16].strip() in self.heavy_atom_names},
                             set(self.heavy_atom_names))

            provenance = result.preparation_provenance[-1]
            self.assertEqual(provenance.operation, "restore_native_rigid_cofactor")
            self.assertIn(self.nad_artifact, provenance.source_artifacts)
            self.assertIn(self.target_artifact, provenance.source_artifacts)
            self.assertIn("paper reports NADH", provenance.details[0])
            context = Path(provenance.output_artifacts[0].uri)
            context_structure = gemmi.read_structure(str(context))
            context_nad = _find_residue(context_structure, "NAD:A:302")
            self.assertEqual(tuple(sorted(atom.name.strip() for atom in context_nad)),
                             self.heavy_atom_names)

            native = Chem.MolFromMolFile(
                str(CASE / "structures/9PFL/native.sdf"), sanitize=True, removeHs=False)
            native_with_hydrogens = Chem.AddHs(native, addCoords=True)
            native_sdf = Path(raw) / "native-ligand.sdf"
            writer = Chem.SDWriter(str(native_sdf))
            writer.write(native_with_hydrogens)
            writer.close()
            native_ligand = Path(raw) / "native-ligand.pdbqt"
            ligand_preparation = subprocess.run(
                (str(VENV / "bin/mk_prepare_ligand.py"), "-i",
                 str(native_sdf), "-o", str(native_ligand)),
                cwd=raw, capture_output=True, text=True, check=False)
            self.assertEqual(ligand_preparation.returncode, 0, ligand_preparation.stderr)
            scored = subprocess.run(
                (str(VINA_BIN), "--score_only", "--receptor", result.receptor.uri,
                 "--ligand", str(native_ligand),
                 "--center_x", str(result.center[0]), "--center_y", str(result.center[1]),
                 "--center_z", str(result.center[2]), "--size_x", str(result.size[0]),
                 "--size_y", str(result.size[1]), "--size_z", str(result.size[2])),
                cwd=raw, capture_output=True, text=True, check=False)
            self.assertEqual(scored.returncode, 0, scored.stderr)
            self.assertIn("Estimated Free Energy of Binding", scored.stdout)

    @unittest.skipUnless(HAS_LOCAL_TOOLS, "requires local Vina 1.2.7 and Meeko receptor/ligand binaries")
    def test_wrong_target_and_cofactor_identities_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="rigid-cofactor-mismatch-", dir=CASE) as raw:
            value = _docking_input(self.target_artifact)
            base = _base_preparer(Path(raw))
            wrong_target = replace(self.target_artifact, id="different-target-artifact")
            with self.assertRaisesRegex(ValueError, "target artifact lineage mismatch"):
                RigidCofactorInputPreparer(base, (self._spec(wrong_target),)).prepare(value)

            wrong_identity = replace(self.identity, inchikey="WRONG-INCHIKEY")
            with self.assertRaisesRegex(ValueError, "exact chemical identity mismatch"):
                RigidCofactorInputPreparer(
                    base, (self._spec(self.target_artifact, wrong_identity),)).prepare(value)

    def test_missing_and_ambiguous_auth_residues_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "resolve exactly once"):
            _find_residue(self.structure, "NAD:A:999")

        duplicated = self.structure.clone()
        chain = duplicated[0].find_chain("A")
        chain.add_residue(self.nad.clone())
        with self.assertRaisesRegex(ValueError, "resolve exactly once"):
            _find_residue(duplicated, "NAD:A:302")

    def _spec(self, target_artifact, identity=None):
        return RigidCofactorSpec(self.nad_artifact, identity or self.identity,
                                 "NAD:A:302", target_artifact)


def _docking_input(target_artifact):
    target_data = RigidCofactorTests.binding["target"]
    pocket_data = RigidCofactorTests.binding["pocket"]
    target = VerifiedTargetIdentity(
        target_data["kind"], target_data["identifier"], tuple(target_data["chains"]),
        target_artifact, target_data["provider"], target_data["provider_version"],
        target_data["requested_value"], target_data["metadata_url"],
        target_data["coordinate_url"])
    pocket_artifact = replace(
        ArtifactRef(**pocket_data["artifact"]), uri=str(POCKET_PATH.resolve(strict=True))
    )
    box = pocket_data["box"]
    pocket = PocketBinding(
        pocket_data["pocket_id"], pocket_data["target_identifier"], pocket_data["chain"],
        pocket_data["numbering_scheme"], pocket_data["source_kind"],
        tuple(pocket_data["residues"]), pocket_artifact, pocket_data["provider"],
        pocket_data["provider_version"], target_artifact.id, pocket_data["reference_ligand"],
        PocketGeometry(tuple(box["center"]), tuple(box["size"]), box["units"],
                       box["method"], box["margin"]))
    config = DockingConfig(pose_count=1, score_name="vina_affinity_kcal_per_mol",
        score_direction="lower_is_better", exhaustiveness=1, cpu=1, seed=23,
        energy_range=5.0)
    ligand = MolecularInputBinding(
        "full", RigidCofactorTests.binding["smiles"],
        RigidCofactorTests.binding["inchikey"], True)
    return DockingInput(ligand, target, pocket, config, "autodock-vina", "1.2.7")


def _base_preparer(temp_root, run_id_factory=None):
    executables = VENV / "bin"
    configuration = DynamicVinaConfig(
        VINA_BIN,
        executables / "mk_prepare_ligand.py", executables / "mk_prepare_receptor.py",
        temp_root / "runs", "1.2.7", meeko.__version__,
        docking_config=DockingConfig(pose_count=1,
            score_name="vina_affinity_kcal_per_mol", exhaustiveness=1, cpu=1, seed=23,
            energy_range=5.0),
        component_policy=ReceptorComponentPolicy(
            removable_components=tuple(RigidCofactorTests.binding["removable_components"])))
    return DynamicVinaInputPreparer(ROOT, configuration,
        conformer=RDKitConformerBuilder(seed=23, max_iterations=500),
        run_id_factory=run_id_factory)


if __name__ == "__main__":
    unittest.main()
