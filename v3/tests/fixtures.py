"""Fixtures for the simulation smoke tests.

The protein is a real structure: crambin (PDB 1CRN), downloaded once and
kept under `v3/evidence/md/`. The synthetic peptide that an earlier draft
tried to build could not satisfy the Amber templates — a hand-made residue
lacks the exact hydrogen pattern they match on — and the failure was in the
fixture, not in the simulation code. Using a real structure removes that
whole class of confusion.

The ligand is synthetic: a single carbon, far enough from the protein to
avoid a clash. It exists to exercise the code path and says nothing about
any biological system.

The structure's digest is asserted in the tests, so a changed file cannot
quietly change the numbers.
"""

import hashlib
from pathlib import Path

from openmm import Vec3, app, unit

#: The real structure used by the smoke test.
CRAMBIN = Path(__file__).resolve().parents[1] / "evidence" / "md" / "1crn.pdb"

#: The SHA-256 of the structure as it was fetched.
CRAMBIN_SHA256 = "42199a30a0701864a2a5cc76cd7f35cc544cd0e65fbcf63e03c166543249b811"


def crambin_pdb():
    """The crambin PDB bytes."""
    return CRAMBIN.read_bytes()


def crambin_digest():
    """The digest of the structure on disk."""
    return hashlib.sha256(CRAMBIN.read_bytes()).hexdigest()


def ligand_topology():
    """A single-carbon ligand, far enough from the protein to avoid clashes."""
    topology = app.Topology()
    chain = topology.addChain()
    residue = topology.addResidue("LIG", chain)
    topology.addAtom("C1", app.element.carbon, residue)
    return topology, unit.Quantity([Vec3(60.0, 40.0, 40.0)], unit.nanometer)


def ligand_sdf():
    """A minimal V2000 three-dimensional SDF with one carbon.

    The block is legal V2000: name line, program line, comment line, counts
    line, the atom block with its integer fields, then `M  END`. An earlier
    fixture wrote floats into the integer fields of the atom line and added a
    second counts line where a bond block would go. Open Babel tolerated that;
    a conforming reader does not, and RDKit refused the block outright. A
    fixture that only one lenient parser accepts tests the parser's leniency,
    not the code.
    """
    return (
        "ligand\n"
        "  YCG\n"
        "synthetic ligand for the MD smoke test\n"
        "  1  0  0  0  0  0  0  0  0  0999 V2000\n"
        "   60.0000   40.0000   40.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "M  END\n"
        "$$$$\n"
    ).encode()
