"""Simulador de transações Pix com golpes e redes de contas laranja.

Gera uma população bancária fictícia, o comportamento normal dos clientes e
golpes com rótulo conhecido. Nenhum dado pessoal real é usado.
"""

from sentinela.simulator.config import SimConfig, load_config
from sentinela.simulator.engine import SimulationResult, simulate

__all__ = ["SimConfig", "SimulationResult", "load_config", "simulate"]
