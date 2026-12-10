import numpy as np
from scipy.optimize import root
from typing import Union
from .designers import (
    HvSourceDesigner,
    LvSourceDesigner,
    XCellDesigner,
    LDesigner,
    LStarDesigner,
    CDesigner,
)
from .design_solution import DesignSolution
from .designers.base import DesignConnections
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box
from tqdm import tqdm
import logging

logger = logging.getLogger(__name__)


class DesignSolver:
    """Resolution of the design loop (paper, Section III-A).

    Every block k is a function (y_k, z_k) = g_k(x_k) of its inputs x_k. All the
    connections between blocks are opened: the inputs of all blocks are the
    unknowns, and the solver looks for x such that x = A^T y(x) (eq. (10)), A
    being the connection matrix (by default: each block connected to its
    neighbours in the chain). The system is solved with the Powell hybrid method
    of MINPACK (scipy.optimize.root), from the initial guesses x0 of the blocks.
    """

    def __init__(self):
        self._iterations = 0
        self._pbar = None

    def get_in_and_out_lengths(self, converter_chain):
        """return length of each input left and input right and length of each output left and output righ"""

        inputs_lengths = [size for b in converter_chain for size in b.xsize()]

        outputs_lengths = [size for b in converter_chain for size in b.ysize()]

        return (inputs_lengths, outputs_lengths)

    def get_final_connection_matrix(self, converter_chain, connection_matrix):
        """connection matrix depend of each input and output length"""
        # NOTE: taking into account only inputs left/right and output left/right, the matrix is evident.

        in_lengths, out_lengths = self.get_in_and_out_lengths(converter_chain)

        # expand connection matrix to the good sizes
        all_rows = []
        for krow, row in enumerate(connection_matrix):
            row_bloc = []
            for kcol, col in enumerate(row):
                if col:
                    one_bloc = np.eye(out_lengths[krow], in_lengths[kcol])
                else:
                    one_bloc = np.zeros((out_lengths[krow], in_lengths[kcol]))
                row_bloc.append(one_bloc)
            all_rows.append(row_bloc)
        final_connection_matrix = np.block(all_rows)

        return final_connection_matrix

    def get_left_right_indices(self, inputs_lengths) -> list[tuple[list[int], list[int]]]:
        """get a list of tuples (indices_for_inputs_left, indices_for_inputs_right)
        the list size is equal to the chain of blocks
        """
        s = 0
        x_idx = []
        # inputs comes by two (left, right)
        for in_left_size, in_right_size in zip(inputs_lengths[:-1:2], inputs_lengths[1::2]):
            x_idx.append(
                (
                    list(range(s, s + in_left_size)),
                    list(range(s + in_left_size, s + in_left_size + in_right_size)),
                )
            )
            s += in_left_size + in_right_size
        return x_idx

    def get_designconnections(self, x_flatten, x_indices):
        """generate list of designconnection using x_flatten"""
        r = []
        for idx in x_indices:
            r.append(DesignConnections(x_flatten[idx[0]], x_flatten[idx[1]]))
        return r

    def x0_flatten(self, designer_chain):
        """get x0 of each block and flattened it"""

        # get x0
        x0 = []
        for block in designer_chain:
            x_tmp = block.x0(designer_chain)
            logger.debug("{}, {}".format(block, x_tmp))
            x0.append(x_tmp.left)
            x0.append(x_tmp.right)
        logger.debug("x0 : {}".format(np.block(x0)))
        return np.block(x0)

    def eval_chain(self, converter_chain, x_flatten):
        """return y_flatten"""
        # get in and out left size array and right size array
        [in_lengths, _] = self.get_in_and_out_lengths(converter_chain)

        # get left and right indices for each block
        in_indices = self.get_left_right_indices(in_lengths)

        return self.eval_chain_with_input_indices(converter_chain, x_flatten, in_indices)

    def eval_chain_with_input_indices(self, converter_chain, x_flatten, input_indices):
        """return y_flatten

        x_flatten is sorted for left to right
        (input block1 left, input block1 right, input block2 left, input block2 right, ...etc)

        as design functions needs DesignConnections(right, left)

        we must find in x_flatten which x are input right of block k and which x are input left of block k
        then we need the list of indices inputs (input_indices)

        """
        all_y = []
        designsolution = DesignSolution(converter_chain)
        for kBlock, (block, indices) in enumerate(zip(converter_chain, input_indices)):
            # indices[0]: left indices, indices[1]: right indices
            y = block.design(
                DesignConnections(x_flatten[indices[0]], x_flatten[indices[1]]),
                designsolution.blocks[kBlock],
            )
            all_y.append(y.left)
            all_y.append(y.right)

        return np.block(all_y), designsolution

    def get_default_connection_mx(self, converter_chain):
        # THEN WE ASSUME the converter_chain is ordered
        n_designers = len(converter_chain)
        connexion_gauche = np.diag(np.ones(n_designers - 1), -1)
        connexion_droite = np.diag(np.ones(n_designers - 1), 1)
        a_gauche = np.array([[0, 1], [0, 0]])
        a_droite = np.array([[0, 0], [1, 0]])
        return np.kron(connexion_gauche, a_gauche) + np.kron(connexion_droite, a_droite)
        # d1 = np.r_[[0, 1] * n_designers, [0, 0, 0]]
        # d2 = np.r_[[0, 0, 0], [1, 0] * n_designers]
        # return np.diag(d1, 1) + np.diag(d2, -1)

    def solve(self, converter_chain, connection_matrix=None, verbose=True):
        """Solve the design loop of a chain of designers and return its
        DesignSolution (its _x is None if no solution was found).

        connection_matrix: block connections, for a chain whose blocks are not
        given in order; by default, each block is connected to its neighbours.
        verbose: show a progress bar.
        """
        # get list of blocks
        if isinstance(converter_chain, dict):
            converter_chain = list(converter_chain.values())
        # check if we have the minimum necessary of designers
        has_HvSource = any(isinstance(x, HvSourceDesigner) for x in converter_chain)
        has_LvSource = any(isinstance(x, LvSourceDesigner) for x in converter_chain)
        has_xCell = any(isinstance(x, XCellDesigner) for x in converter_chain)

        if not (has_HvSource and has_LvSource and has_xCell):
            raise ValueError("the chain must have at least HvSource, LvSource and xCell")

        # system level connection_matrix
        if connection_matrix is not None:
            new_order = self._reorder_chain(connection_matrix)
            converter_chain = [converter_chain[idx] for idx in new_order]

        connection_matrix = self.get_default_connection_mx(converter_chain)

        # get in and out left size array and right size array
        [in_lengths, out_lengths] = self.get_in_and_out_lengths(converter_chain)

        # get left and right indices for each block
        in_indices = self.get_left_right_indices(in_lengths)

        final_connection_matrix = self.get_final_connection_matrix(
            converter_chain, connection_matrix
        )

        def findzeros(x, csv_chain, inputs_indices):
            self._iterations += 1
            logger.debug("iter: %d", self._iterations)
            self._pbar.update()
            y, designsolution = self.eval_chain_with_input_indices(csv_chain, x, inputs_indices)
            logger.debug(designsolution)
            delta = x - final_connection_matrix.T @ y
            logger.debug(delta)
            return delta
            # return y - final_connection_matrix @ x # HACK: DO NOT WORK, WHY ?

        x0 = self.x0_flatten(converter_chain)

        # logger.debug(x0)
        if verbose:
            is_disabled = logger.getEffectiveLevel() > logging.INFO
        else:
            is_disabled = True
        self._iterations = 0
        with tqdm(total=(len(x0) + 1) * 100, disable=is_disabled, desc="solving") as self._pbar:
            sol = root(findzeros, np.block(x0), args=(converter_chain, in_indices))
            # logger.debug(sol.x)
            y, designsolution = self.eval_chain_with_input_indices(
                converter_chain, sol.x, in_indices
            )
        if sol.success:
            designsolution._x = sol.x
        else:
            logger.error("No solution")
            raise ValueError("no solution found")
            designsolution._x = None

        # get all Xcells
        for kBlock, block in enumerate(converter_chain):
            if isinstance(block, XCellDesigner):
                bs = designsolution.blocks[kBlock]
                # losses method return a swCellMx :-/
                bs.components.update({"swCellMx": block.losses(vHv=bs.v1, vLv=bs.v2, iLv=bs.i2)})

        return designsolution
        # it seems the system has a fix point.(it converges with a loop)
        # x = np.block(x0)
        # y = final_connection_matrix @ x
        # for iter in range(100):
        #     y_old = y
        #     y = eval_chain(cvs_chain, x, get_left_right_indices(inputs_lengths))
        #     x = final_connection_matrix.T @ y

    @staticmethod
    def _block2x2(a_matrix):
        """
        block2x2
        make a matrix of shape : (n_block, n_block, 2, 2)
        """
        nrow, ncol = a_matrix.shape
        C = np.zeros((nrow // 2, ncol // 2, 2, 2))
        for row in range(nrow // 2):
            for col in range(ncol // 2):
                C[row, col] = a_matrix[2 * row : 2 * row + 2, 2 * col : 2 * col + 2]
        return C

    @staticmethod
    def _reorder_chain(connection_matrix):
        """
        _reorder_chain(connection_matrix)->list[]
        the list give the index of the new order of the designer_chain
        """
        n_block = connection_matrix.shape[0] // 2
        # we sum the rows
        row_sum = np.sum(connection_matrix, axis=0)
        # we search the first bloc (which have only one block to its right)
        for k_block in range(0, n_block, 2):
            if np.array_equal([0, 1], row_sum[k_block : k_block + 2]):
                # only the right input is connected to block k_b (the left input is not connected)
                kFirst = k_block // 2
        # we will search the block which are to right of the current block
        # we reshape the connection matrix to have the shape (nblock, nblock, 2, 2)
        # columns are inputs, row are outputs
        blocks_m = DesignSolver._block2x2(connection_matrix)
        # the colonn idx block is to the left of row idx block
        left_of = np.array([[0, 1], [0, 0]])
        new_order = [kFirst]
        current_block_idx = kFirst
        while current_block_idx is not None:
            result = np.flatnonzero(
                [
                    np.array_equal(connexion_mx, left_of)
                    for connexion_mx in blocks_m[:, current_block_idx]
                ]
            )
            if result.size > 0:
                new_order.append(int(result[0]))
                current_block_idx = new_order[-1]
            else:
                current_block_idx = None
        return new_order


def solve_design(designer_chain, matrix=None):
    """return a DesignSolution"""
    design_solver = DesignSolver()
    if matrix is None:
        return design_solver.solve(designer_chain)
    else:
        return design_solver.solve(designer_chain, matrix)
