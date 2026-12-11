"""Minimize avoidable connector crossings within automatic graph bands."""
from collections import defaultdict


def reduce_crossings(bands, rank, edges, *, preserve=False, pinned=()):
    """Improve a fixed source graph without moving entities across columns or bands.

    The objective counts inverted endpoint pairs for edges sharing a pair of
    columns. It is a projection of route geometry, not a measurement of rendered
    curves, and neither endpoint direction nor certainty participates in ordering.
    """
    locations={name:(band,column) for band,columns in bands.items()
               for column,names in columns.items() for name in names}
    sequences=defaultdict(list)
    for name,record in locations.items():
        sequences[rank[name]].append(name)
    y={}
    for col in sequences:
        i=0
        for columns in bands.values():
            for name in columns.get(col,[]):
                y[name]=i
                i+=1
    lines={}
    for edge in edges:
        a,b=edge["source"],edge["target"]
        if rank[a]==rank[b] or edge["kind"]=="feedback":
            continue
        if rank[b]<rank[a]:
            a,b=b,a
        lines.setdefault((rank[a],rank[b]),set()).add((a,b))

    neighbors=defaultdict(lambda:defaultdict(set))
    for section in lines.values():
        for a,b in section:
            neighbors[a][rank[b]].add(b)
            neighbors[b][rank[a]].add(a)

    def total_crossings():
        count=0
        for (_,right),section in lines.items():
            frequency=[0]*len(sequences[right])
            ordered=defaultdict(set)
            for a,b in section:
                ordered[y[a]].add(y[b])
            for group in sorted(ordered):
                for level in ordered[group]:
                    count+=sum(frequency[level+1:])
                for level in ordered[group]:
                    frequency[level]+=1
        return count

    initial=total_crossings()
    moves=0
    blocked=set(pinned)
    if not preserve:
        for _ in range(10):
            changes=0
            for columns in bands.values():
                for _,names in sorted(columns.items()):
                    for i in range(len(names)-1):
                        a,b=names[i:i+2]
                        if a in blocked or b in blocked:
                            continue
                        delta=0
                        for col in neighbors[a].keys() & neighbors[b].keys():
                            for c in neighbors[a][col]:
                                for d in neighbors[b][col]:
                                    delta+=(y[c]<y[d])-(y[c]>y[d])
                        if delta<0:
                            y[a],y[b]=y[b],y[a]
                            names[i],names[i+1]=b,a
                            changes+=1
            moves+=changes
            if not changes:
                break
    final=total_crossings()
    if final>initial:
        raise AssertionError("Layout optimization changed the graph unexpectedly")
    return {"initial_inverted_endpoint_pairs":initial,"final_inverted_endpoint_pairs":final,
            "accepted_adjacent_swaps":moves,"semantics_preserved":True}

