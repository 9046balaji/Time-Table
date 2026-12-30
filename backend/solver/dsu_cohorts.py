"""
backend/solver/dsu_cohorts.py
Disjoint Set Union (DSU / Union-Find) with Path Compression & Rank for Cohort Grouping.

Synthesized from Section 5.5 of Timetable_Mathematical_Formulations_And_Data_Structures_Optimization_Report.md:
- Implements O(alpha(N)) Disjoint Set Union with path compression and union-by-rank.
- Efficiently clusters connected components of student sections that share elective cohorts,
  combined courses (e.g., the 26 official combined cross-branch groups from HC-13), or shared venues.
- Ensures all sections belonging to a combined group are assigned identical room allocations
  and synchronized time slots without pairwise Cartesian product checks.
"""

from collections import defaultdict
from typing import Dict, List, Set, Optional, Any, Hashable, TypeVar

Node = TypeVar("Node", bound=Hashable)


def cohort_root(parents: Dict[Node, Node], node: Node) -> Node:
    """Compress existing paths without normalizing identifiers or inventing members."""
    while parents[node] != node:
        parents[node] = parents[parents[node]]
        node = parents[node]
    return node


def link_to_primary(parents: Dict[Node, Node], primary: Node, secondary: Node) -> Node:
    """The primary owns the synchronized resource, regardless of tree rank."""
    root = cohort_root(parents, primary)
    parents[cohort_root(parents, secondary)] = root
    return root


class DSUCohorts:
    """
    Disjoint Set Union (Union-Find) with path compression and union by rank.
    """

    def __init__(self, elements: Optional[List[str]] = None) -> None:
        self.parent: Dict[str, str] = {}
        self.rank: Dict[str, int] = {}
        self.group_metadata: Dict[str, Dict[str, Any]] = {}

        if elements:
            for elem in elements:
                self.make_set(elem)

    def make_set(self, x: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Initializes a new singleton set."""
        norm_x = x.strip().upper()
        if norm_x not in self.parent:
            self.parent[norm_x] = norm_x
            self.rank[norm_x] = 0
            self.group_metadata[norm_x] = metadata or {}

    def find(self, x: str) -> str:
        """Finds representative root with path compression (nearly O(1) amortized)."""
        norm_x = x.strip().upper()
        if norm_x not in self.parent:
            self.make_set(norm_x)
            return norm_x

        return cohort_root(self.parent, norm_x)

    def union(self, x: str, y: str, merged_meta: Optional[Dict[str, Any]] = None) -> str:
        """
        Unions the sets containing x and y using union-by-rank.
        Returns the root representative of the merged set.
        """
        root_x = self.find(x)
        root_y = self.find(y)

        if root_x == root_y:
            return root_x

        # Union by rank
        if self.rank[root_x] < self.rank[root_y]:
            self.parent[root_x] = root_y
            new_root = root_y
        elif self.rank[root_x] > self.rank[root_y]:
            self.parent[root_y] = root_x
            new_root = root_x
        else:
            self.parent[root_y] = root_x
            self.rank[root_x] += 1
            new_root = root_x

        if merged_meta:
            self.group_metadata[new_root].update(merged_meta)

        return new_root

    def connected(self, x: str, y: str) -> bool:
        """Returns True if x and y belong to the same connected component."""
        return self.find(x) == self.find(y)

    def get_all_components(self) -> Dict[str, List[str]]:
        """Returns a mapping from root representative to list of member elements."""
        components = defaultdict(list)
        for elem in list(self.parent.keys()):
            root = self.find(elem)
            components[root].append(elem)
        return dict(components)

    def get_components(self) -> Dict[str, List[str]]:
        """Alias for get_all_components."""
        return self.get_all_components()

    def get_component_members(self, x: str) -> List[str]:
        """Returns all members belonging to the component of x."""
        root = self.find(x)
        return [elem for elem in self.parent if self.find(elem) == root]

    def get_component_size(self, x: str) -> int:
        """Returns the number of elements in the component containing x."""
        return len(self.get_component_members(x))

    @classmethod
    def from_combined_cohort_list(cls, combined_groups: List[Dict[str, Any]]) -> "DSUCohorts":
        """
        Factory method building connected components from the official 26 combined cohort definitions.
        """
        dsu = cls()
        for grp in combined_groups:
            sec_ids = [str(sid).strip().upper() for sid in grp.get("section_ids", []) if str(sid).strip()]
            if not sec_ids:
                continue

            primary = sec_ids[0]
            dsu.make_set(primary, metadata={
                "designated_room": grp.get("room_id") or grp.get("room"),
                "subject_ids": grp.get("subject_ids", []),
            })

            for sec in sec_ids[1:]:
                dsu.make_set(sec)
                dsu.union(primary, sec)

        return dsu
