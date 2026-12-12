"""Check serialized SVG edits at element, attribute and character-data level."""
def permit(scope,root,target,edit):
    slots=scope.setdefault("allow",{})
    idx={node:i for i,node in enumerate(root.iter())}
    i=idx[target]
    for name,value in edit.get("expect_attributes",{}).items():
        if target.get(name)!=value:
            raise ValueError("Stale attribute "+name+" for "+str(target.get("id")))
    slots.setdefault(i,set()).update("@"+attr for attr in edit.get("attributes",{}))
    if "text" in edit or "replace_fragment" in edit:
        for item in target.iter():
            slots.setdefault(idx[item],set()).add("text")
            if item is not target:slots[idx[item]].add("tail")

def compare(before,after,scope):
    src=list(before.iter())
    dst=list(after.iter())
    if len(src)!=len(dst):raise ValueError("SVG object count changed during a local edit")
    differences=[]
    clean=0
    for i,(a,b) in enumerate(zip(src,dst)):
        if (a.tag,len(a),a.get("id"))!=(b.tag,len(b),b.get("id")):
            raise ValueError("SVG object order, type, parent or id changed")
        keys=set(a.attrib)|set(b.attrib)
        changes=["@"+k for k in sorted(keys) if a.get(k)!=b.get(k)]
        if (a.text or "")!=(b.text or ""):changes.append("text")
        if (a.tail or "")!=(b.tail or ""):changes.append("tail")
        if set(changes)-scope["allow"].get(i,set()):
            raise ValueError("Unrequested SVG edit at element "+str(i))
        if changes:differences.append({"element_index":i,"id":a.get("id"),"slots":changes})
        else:clean+=1
    return {"equal_elements":clean,"total_elements":len(src),"changes":differences,
            "criterion":"XML element tags, child count, order, IDs, attributes, text and tails"}
