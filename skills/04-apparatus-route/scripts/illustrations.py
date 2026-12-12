"""Small editable, schematic symbols. Only the author's explicit mapping selects them."""
DRAWINGS = {
    "beam": ["M4 20 H43 M34 13 L43 20 L34 27", "M5 10 H26 M5 30 H26"],
    "prism": ["M13 34 L24 7 L36 34 Z", "M2 19 H19 L30 21 M30 21 L47 13 M30 21 L47 23 M30 21 L47 33"],
    "sensor": ["M22 8 H36 V33 H22 Z M36 20 H46", "M3 12 L17 19 M4 24 L16 24 M11 19 L17 19 L14 14"],
    "board": ["M10 7 H38 V34 H10 Z M18 15 H30 V26 H18 Z", "M4 13 H10 M4 20 H10 M4 27 H10 M38 13 H44 M38 20 H44 M38 27 H44"],
    "lens": ["M24 3 Q8 20 24 38 Q40 20 24 3 Z", "M1 11 H20 M1 29 H20 M28 11 L46 20 L28 29"],
    "sample": ["M13 6 H35 M17 6 V31 Q24 40 31 31 V6", "M17 20 Q20 18 24 20 T31 20"],
    "readout": ["M5 5 V34 H44", "M7 27 H14 L19 13 L25 29 L30 22 H42"],
    "storage": ["M8 10 C8 2 40 2 40 10 V31 C40 39 8 39 8 31 Z", "M8 10 C8 18 40 18 40 10 M8 21 C8 29 40 29 40 21"],
    "inlet": ["M5 14 H40 V26 H5", "M1 20 H31 M26 16 L31 20 L26 24"],
    "cell": ["M9 7 H39 V34 H9 Z M2 20 H9 M39 20 H46", "M15 12 V29 M33 12 V29"],
    "filter": ["M10 6 H38 V34 H10 Z M1 20 H10 M38 20 H47", "M10 31 L35 6 M10 19 L23 6 M19 34 L38 15 M31 34 L38 27"],
    "gauge": ["M24 37 V30 A13 13 0 1 1 24.01 30", "M24 18 L30 11 M15 17 H17 M31 17 H33"]
}

def symbol(group,element,name,key,x,y,color):
    if name not in DRAWINGS:
        raise ValueError("Unknown illustration type "+str(name))
    item=element(group,"g",id="symbol-"+key,transform=f"translate({x} {y})",data_symbol=name,
                 fill="none",stroke_linejoin="round",stroke_linecap="round",stroke_width=2)
    for path,stroke in zip(DRAWINGS[name],["#17364A",color]):
        element(item,"path",d=path,stroke=stroke)

def stamp(group,element,node):
    refs=node.get("refs") or []
    if isinstance(refs,dict):
        refs=[refs]
    sources=" | ".join(str(ref["path"])+" · "+str(ref["locator"]) for ref in refs)
    element(group,"title").text=sources
    group.set("data-origin",sources)
