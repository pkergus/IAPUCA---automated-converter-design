"""
Module for printing design solutions using rich library for better display in terminal.
This module avoids circular dependencies between DesignSolver and DesignSolution.
"""

import numpy as np
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box
from ..components import Inductor, Capacitor
# Import designer classes here to avoid circular dependency
from ..designers import LDesigner, LStarDesigner, CDesigner, XCellDesigner


def print_solution(design_sol, connection_matrix=None):
    """
    Print solution with rich library for better display in terminal.
    
    Args:
        design_sol: DesignSolution object containing the solution
        connection_matrix: Optional connection matrix
    """
    # Import here to avoid circular dependency
    from ..design_solver import DesignSolver
    design_solver = DesignSolver()
    
    # Generate converter_chain from design_sol
    converter_chain = design_sol.make_chain()
    
    if isinstance(converter_chain, dict):
        converter_chain = list(converter_chain.values())
    if connection_matrix is None:
        connection_matrix = design_solver.get_default_connection_mx(converter_chain)
    final_connection_matrix = design_solver.get_final_connection_matrix(
        converter_chain, connection_matrix
    )
    y = final_connection_matrix @ design_sol._x

    [in_lengths, out_lengths] = design_solver.get_in_and_out_lengths(converter_chain)

    column_width = 10  #
    description_row = []
    left_right_row = []
    results_row = []
    kBlock = 0

    for b, inputs, outputs in zip(
        converter_chain,
        design_solver.get_designconnections(design_sol._x, design_solver.get_left_right_indices(in_lengths)),
        design_solver.get_designconnections(y, design_solver.get_left_right_indices(out_lengths)),
    ):
        description_row.append(
            Panel(
                str(b.ddrivers).split("\n", 1)[1],
                width=2 * column_width,
                box=box.MINIMAL,
                padding=0,
            ),
        )
        block_table2 = Table.grid(padding=0, pad_edge=False, collapse_padding=True)
        block_table2.add_row(
            Panel(
                "<out\n"
                + "\n".join([f"{n:.3g}" for n in outputs.left])
                + "\n>in\n"
                + "\n".join([f"{n:.3g}" for n in inputs.left]),
                width=column_width,
                title="left",
                padding=0,
            ),
            Panel(
                "in<\n"
                + "\n".join([f"{n:.3g}" for n in inputs.right])
                + "\nout>\n"
                + "\n".join([f"{n:.3g}" for n in outputs.right]),
                width=column_width,
                title="right",
                expand=False,
                padding=0,
            ),
        )
        left_right_row.append(Panel(block_table2, padding=0, box=box.MINIMAL))


        if isinstance(b, LDesigner):
            if isinstance(b, LStarDesigner):
                nP = f"{b.nP}x"
            else:
                nP = ""
            # Get inductor from block solution components
            inductor = None
            for comp in design_sol.blocks[kBlock].components.values():
                if isinstance(comp, Inductor):
                    inductor = comp
                    break
            if inductor is not None:
                results_row.append(f"{nP}{inductor.weight:.3g} kg\n{
                    nP}{inductor.losses:.3g} W")
            else:
                results_row.append(" ")
        elif isinstance(b, CDesigner):
            # Get capacitor from block solution components
            capacitor = None
            for comp in design_sol.blocks[kBlock].components.values():
                if isinstance(comp, Capacitor):
                    capacitor = comp
                    break
            if capacitor is not None:
                results_row.append(f"{capacitor.weight:.3g} kg\n{
                    capacitor.losses:.3g} W")
            else:
                results_row.append(" ")
        elif isinstance(b, XCellDesigner):
            txt = ""
            for k, v in design_sol.blocks[kBlock].components.items():
                txt += f"{k}: {v.losses:.3g} W\n"
            results_row.append(txt)
        else:
            results_row.append(" ")
        kBlock += 1

    la_table = Table(padding=0, collapse_padding=True, pad_edge=False)
    for b in converter_chain:
        la_table.add_column(f"{b.name}", justify="center")
    la_table.add_row(*description_row)
    la_table.add_row(*left_right_row)
    la_table.add_row(*results_row)
    console = Console()
    console.print(la_table)


def get_designconnections(x_flatten, x_indices):
    """
    Generate list of designconnection using x_flatten.
    
    Args:
        x_flatten: Flattened array of values
        x_indices: List of indices
        
    Returns:
        List of DesignConnections objects
    """
    from ..designers.base import DesignConnections
    
    r = []
    for idx in x_indices:
        r.append(DesignConnections(x_flatten[idx[0]], x_flatten[idx[1]]))
    return r
