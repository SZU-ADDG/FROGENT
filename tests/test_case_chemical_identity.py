import math
import unittest

try:
    from meeko import MoleculePreparation, PDBQTWriterLegacy
    from rdkit import Chem
    from rdkit.Chem import AllChem
    HAS_RDKIT_MEEKO = True
except ImportError:
    HAS_RDKIT_MEEKO = False

from agent.docking.docking_microstates import RDKitStateInspector, _same_parent
from agent.docking.docking_pose_complex import _hydrogen_pairs, _pdbqt_atoms, _smiles_index


GSK046 = "CC(=O)Nc1c(F)cc(C(=O)N[C@H]2CC[C@H](O)CC2)cc1O[C@@H](C)c1ccccc1"


@unittest.skipUnless(HAS_RDKIT_MEEKO, "requires optional rdkit and meeko packages")
class RealChemicalIdentityTests(unittest.TestCase):
    def test_gsk046_amide_protonation_preserves_stereochemical_parent(self):
        inspector = RDKitStateInspector()
        source = inspector.inspect(GSK046)
        anion = inspector.inspect(GSK046.replace("C(=O)N[C@H]", "C(=O)[N-][C@H]"))
        _same_parent(source, anion, "protonation")
        inverted = inspector.inspect(GSK046.replace("O[C@@H](C)", "O[C@H](C)"))
        with self.assertRaisesRegex(ValueError, "stereochemistry|connectivity"):
            _same_parent(source, inverted, "stereochemical inversion")

    def test_meeko_hydrogen_parents_use_smiles_atom_indices(self):
        molecule = Chem.AddHs(Chem.MolFromSmiles(GSK046))
        self.assertEqual(AllChem.EmbedMolecule(molecule, randomSeed=20261214), 0)
        setup = MoleculePreparation().prepare(molecule)[0]
        text, success, error = PDBQTWriterLegacy.write_string(setup)
        self.assertTrue(success, error)
        mapping, atoms = _smiles_index(text), _pdbqt_atoms(text)
        pairs = _hydrogen_pairs(text, atoms, mapping)
        self.assertEqual(len(pairs), 3)
        for parent, (_, hydrogen_xyz) in pairs:
            _, parent_xyz = atoms[mapping[parent]]
            self.assertLess(math.dist(parent_xyz, hydrogen_xyz), 1.3)


if __name__ == "__main__":
    unittest.main()
