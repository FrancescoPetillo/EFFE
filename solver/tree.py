"""Game Tree Builder: builds and describes the abstract betting tree of one street."""

from __future__ import annotations

from dataclasses import dataclass, field

from strategy.cfr import GameSpec, Node, Terminal, build_tree

__all__ = ["TreeInfo", "build_tree", "describe_tree"]


@dataclass
class TreeInfo:
    decision_nodes: int = 0
    hero_nodes: int = 0
    villain_nodes: int = 0
    terminals: int = 0
    showdowns: int = 0
    depth: int = 0
    root_actions: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)       # every betting line, e.g. "Check → Bet 75% pot → Call"

    def summary(self) -> str:
        return (f"{self.decision_nodes} nodi decisionali ({self.hero_nodes} hero, {self.villain_nodes} avversario), "
                f"{self.terminals} terminali ({self.showdowns} showdown), profondità {self.depth}")


def describe_tree(spec: GameSpec, max_lines: int = 400) -> TreeInfo:
    root = build_tree(spec)
    info = TreeInfo(root_actions=list(root.labels))

    def walk(node, path: list[str], depth: int) -> None:
        info.depth = max(info.depth, depth)
        if isinstance(node, Terminal):
            info.terminals += 1
            info.showdowns += node.kind == "showdown"
            if len(info.lines) < max_lines:
                info.lines.append(" → ".join(path) + ("  [showdown]" if node.kind == "showdown" else "  [fold]"))
            return
        info.decision_nodes += 1
        if node.player == 0:
            info.hero_nodes += 1
        else:
            info.villain_nodes += 1
        who = "H" if node.player == 0 else "V"
        for label, child in zip(node.labels, node.children):
            walk(child, path + [f"{who}:{label}"], depth + 1)

    walk(root, [], 0)
    return info


def node_count(node: Node | Terminal) -> int:
    if isinstance(node, Terminal):
        return 0
    return 1 + sum(node_count(c) for c in node.children)
