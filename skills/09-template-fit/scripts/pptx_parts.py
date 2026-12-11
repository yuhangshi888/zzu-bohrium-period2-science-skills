"""Inspect, copy and rebind real PowerPoint package parts without flattening slides."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path, PurePosixPath
import posixpath
import re
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as X

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = {"p":P,"a":A,"r":R}
PRES = "ppt/presentation.xml"
TEMPLATE = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
NORMAL = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def tag(namespace,name):
    return f"{{{namespace}}}{name}"


def parse(data):
    return X.fromstring(data,parser=X.XMLParser(resolve_entities=False,no_network=True,huge_tree=False))


def xml(tree):
    return X.tostring(tree,encoding="UTF-8",xml_declaration=True,standalone=True)


def rel_path(name):
    path = PurePosixPath(name)
    return str(path.parent/"_rels"/(path.name+".rels"))


def resolve(part,target):
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


def first(tree,xpath):
    items = tree.xpath(xpath,namespaces=NS)
    return items[0] if items else None


class Package:
    def __init__(self,path: Path):
        with ZipFile(path) as stream:
            items = [item for item in stream.infolist() if not item.is_dir()]
            names = [item.filename for item in items]
            if len(names)!=len(set(names)) or len(names)>15000:
                raise ValueError("Unexpected duplicate or excessive OOXML parts")
            if sum(item.file_size for item in items)>500_000_000:
                raise ValueError("PPTX expands beyond the size limit")
            if any(name.startswith("/") or ".." in PurePosixPath(name).parts for name in names):
                raise ValueError("Invalid PPTX package part name")
            self.parts = {item.filename:stream.read(item) for item in items}
        self.types = self.tree("[Content_Types].xml")
        if PRES not in self.parts:
            raise ValueError("Office package has no presentation.xml")

    def tree(self,name):
        return parse(self.parts[name])

    def rels(self,name):
        return self.tree(rel_path(name)) if rel_path(name) in self.parts else X.Element(tag(REL,"Relationships"))

    def set_tree(self,name,tree):
        self.parts[name] = xml(tree)

    def content_type(self,name):
        extension = PurePosixPath(name).suffix.removeprefix(".")
        for entry in self.types:
            if entry.get("PartName")=="/"+name:
                return entry.get("ContentType")
        return next((x.get("ContentType") for x in self.types if x.get("Extension")==extension),None)

    def set_type(self,name,ctype):
        if not ctype:
            return
        if ctype==self.content_type(name):
            return
        match = next((x for x in self.types if x.get("PartName")=="/"+name),None)
        if match is None:
            match = X.SubElement(self.types,tag(CT,"Override"),PartName="/"+name)
        match.set("ContentType",ctype)

    def target(self,name,rid):
        rel = next((r for r in self.rels(name) if r.get("Id")==rid),None)
        if rel is None or rel.get("TargetMode")=="External":
            raise ValueError(f"Missing internal relationship {name}:{rid}")
        return resolve(name,rel.get("Target"))

    def matches(self,name,kind):
        return [item for item in self.rels(name) if item.get("Type","").endswith("/"+kind)
                and item.get("TargetMode")!="External"]

    def ordered_parts(self,name,xpath):
        tree = self.tree(name)
        return [self.target(name, item.get(tag(R,"id"))) for item in tree.xpath(xpath,namespaces=NS)]

    def slides(self):
        return self.ordered_parts(PRES,"p:sldIdLst/p:sldId")

    def masters(self):
        return self.ordered_parts(PRES,"p:sldMasterIdLst/p:sldMasterId")

    def layouts(self):
        result = {}
        for j,master in enumerate(self.masters(),1):
            for i,part in enumerate(self.ordered_parts(master,"p:sldLayoutIdLst/p:sldLayoutId"),1):
                tree = self.tree(part)
                shape_names = []
                for item in tree.xpath(".//p:ph",namespaces=NS):
                    shape_names.append({"idx":int(item.get("idx","0")),"type":item.get("type","body")})
                common = first(tree, "p:cSld")
                result[f"{j}:{i}"] = {
                    "part":part,"master":master,"name": common.get("name","") if common is not None else "",
                    "type":tree.get("type"), "placeholders":shape_names,
                }
        return result

    def save(self,path):
        self.set_tree("[Content_Types].xml",self.types)
        with ZipFile(path,"w",compression=ZIP_DEFLATED) as stream:
            for name,value in self.parts.items():
                stream.writestr(name,value)


def pptx_copy(source, destination):
    package = Package(source)
    assert package.content_type(PRES) in {TEMPLATE,NORMAL}, "Only .pptx/.potx master templates are supported"
    package.set_type(PRES,NORMAL)
    package.save(destination)


def add_rel(container,kind,target):
    ids = {entry.get("Id") for entry in container}
    index = 1
    while f"rId{index}" in ids:
        index += 1
    token = f"rId{index}"
    X.SubElement(container,tag(REL,"Relationship"),Id=token,Type=f"{R}/{kind}",Target=target)
    return token


def unused_part(name,used):
    if name not in used:
        return name
    path = PurePosixPath(name)
    match = re.match(r"^(.*?)(\d+)$",path.stem)
    stem = match[1] if match else path.stem+"-template-"
    index = int(match[2])+1 if match else 1
    while True:
        replacement = path.with_name(f"{stem}{index}{path.suffix}").as_posix()
        if replacement not in used:
            return replacement
        index += 1


def clone_factory(source,destination):
    remap = {}
    def visit(name):
        if name in remap:
            return remap[name]
        new_name = unused_part(name,destination.parts)
        remap[name] = new_name
        destination.parts[new_name] = source.parts[name]
        destination.set_type(new_name,source.content_type(name))
        if rel_path(name) in source.parts:
            relations = source.rels(name)
            for item in relations:
                if item.get("TargetMode")=="External":
                    continue
                target = visit(resolve(name,item.get("Target")))
                item.set("Target",posixpath.relpath(target,posixpath.dirname(new_name)))
            destination.set_tree(rel_path(new_name),relations)
        return new_name
    return visit


def series(value):
    return value if isinstance(value,list) else [value] if value else []


def choose_layout(layouts,selector=None,kind="body"):
    if selector is not None:
        key = str(selector)
        if key in layouts:
            return key
        matches = [k for k,v in layouts.items() if v["name"].casefold()==key.casefold()]
        if len(matches)!=1:
            raise ValueError(f"Ambiguous or missing target layout {selector!r}. Use a master:layout key")
        return matches[0]
    has_title = {"title","ctrTitle"}
    has_body = {"body","obj","subTitle"}
    has_picture = {"pic","obj","chart","tbl"}
    def rank(item):
        info = item[1]
        ptypes = {p["type"] for p in info["placeholders"]}
        score = 2*bool(ptypes & has_title)
        if kind=="title":
            score += 5*("subTitle" in ptypes) + 4*(info["type"]=="title")
        elif kind=="figure":
            score += 6*("pic" in ptypes) + 2*bool(ptypes & has_picture) + 2*bool(ptypes & has_body)
        else:
            score += 6*bool(ptypes & has_body) + 2*(info["type"] in {"obj","tx","twoObj"})
        return score
    if not layouts:
        raise ValueError("Presentation has no usable slide layouts")
    return max(layouts.items(),key=rank)[0]


def semantic_shape(p_type):
    if p_type in {"title","ctrTitle"}:
        return "title"
    if p_type in {"obj","body","subTitle"}:
        return "body"
    return p_type


def retarget_placeholders(tree,old_list,new_list):
    old = {p["idx"]:p["type"] for p in old_list}
    claimed = set()
    decisions = []
    for item in tree.xpath(".//p:sp/p:nvSpPr/p:nvPr/p:ph | .//p:pic/p:nvPicPr/p:nvPr/p:ph | "
                           ".//p:graphicFrame/p:nvGraphicFramePr/p:nvPr/p:ph",namespaces=NS):
        previous = int(item.get("idx","0"))
        role = item.get("type",old.get(previous,"body"))
        catalog = [p for p in new_list if p["idx"] not in claimed and
                   semantic_shape(p["type"])==semantic_shape(role)]
        exact = next((p for p in catalog if p["type"]==role and p["idx"]==previous),None)
        best = exact or next((p for p in catalog if p["type"]==role),None) or (catalog[0] if catalog else None)
        if best:
            item.set("idx",str(best["idx"]))
            item.set("type",best["type"])
            claimed.add(best["idx"])
            decisions.append({"old":previous,"new":best["idx"],"role":role,"action":"matched"})
        else:
            decisions.append({"old":previous,"role":role,"action":"unmatched"})
    return decisions


def migrate_deck(source,template,out,spec):
    base, model = Package(source),Package(template)
    slide_sources = base.layouts()
    template_layouts = model.layouts()
    by_part = {entry["part"]:entry for entry in slide_sources.values()}
    document = base.tree(PRES)
    docrels = base.rels(PRES)
    entries = first(document,"p:sldMasterIdLst")
    if entries is None:
        entries = X.Element(tag(P,"sldMasterIdLst"))
        document.insert(0,entries)
    used = {int(item.get("id")) for item in entries}
    clone = clone_factory(model,base)
    master_map = {}
    results = []
    for number,slide in enumerate(base.slides(),1):
        rels = base.rels(slide)
        layoutrel = next((entry for entry in rels if entry.get("Type","").endswith("/slideLayout")),None)
        if layoutrel is None:
            raise ValueError(f"Slide {number}: no source layout relationship")
        original = by_part[resolve(slide,layoutrel.get("Target"))]
        kind = ("title" if number==1 else "figure" if any(p["type"]=="pic"
                                                          for p in original["placeholders"]) else "body")
        manual = (spec.get("slide_layouts") or {}).get(str(number),spec.get("default_layout"))
        key = choose_layout(template_layouts,manual,kind=kind)
        match = template_layouts[key]
        master = match["master"]
        if master not in master_map:
            mapped = clone(master)
            master_map[master]=mapped
            token = max(used|{2147483647})+1
            used.add(token)
            rid = add_rel(docrels,"slideMaster",posixpath.relpath(mapped,"ppt"))
            new = X.SubElement(entries,tag(P,"sldMasterId"),id=str(token))
            new.set(tag(R,"id"),rid)
        target_layout = clone(match["part"])
        layoutrel.set("Target",posixpath.relpath(target_layout,posixpath.dirname(slide)))
        base.set_tree(rel_path(slide),rels)
        page = base.tree(slide)
        reconciled = retarget_placeholders(page,original["placeholders"],match["placeholders"])
        if spec.get("inherit_slide_background"):
            existing_bg = first(page,"p:cSld/p:bg")
            if existing_bg is not None:
                existing_bg.getparent().remove(existing_bg)
            page.attrib.pop("showMasterSp",None)
        base.set_tree(slide,page)
        results.append({"slide":number,"from_layout":original["name"],"to_layout":match["name"],
                        "template_key":key,"target_part":target_layout,"placeholders":reconciled})
    if spec.get("use_template_size",True):
        target = first(model.tree(PRES),"p:sldSz")
        existing = first(document,"p:sldSz")
        if target is not None and existing is not None:
            existing.attrib.clear()
            existing.attrib.update(target.attrib)
    base.set_tree(PRES,document)
    base.set_tree(rel_path(PRES),docrels)
    base.save(out)
    return results


def file_size(document):
    size = first(document,"p:sldSz")
    return [int(size.get("cx")),int(size.get("cy"))] if size is not None else []


def fingerprint_tree(data):
    return sha256(X.tostring(parse(data),method="c14n",with_comments=False)).hexdigest()


def input_report(package):
    layouts = package.layouts()
    by_part = {value["part"]:key for key,value in layouts.items()}
    slides = []
    for i,slide in enumerate(package.slides(),1):
        rels = package.matches(slide,"slideLayout")
        layout_part = resolve(slide,rels[0].get("Target")) if rels else None
        notes_rels = package.matches(slide,"notesSlide")
        notes = []
        if notes_rels:
            note_part = resolve(slide,notes_rels[0].get("Target"))
            note_tree = package.tree(note_part)
            for item in note_tree.xpath(".//p:sp[p:nvSpPr/p:nvPr/p:ph[@type='body']]//a:t",namespaces=NS):
                notes.append(item.text or "")
        tree = package.tree(slide)
        shapes = []
        for shape in tree.xpath("p:cSld/p:spTree//*[p:nvSpPr or p:nvPicPr or p:nvGraphicFramePr or "
                                "p:nvGrpSpPr or p:nvCxnSpPr]",namespaces=NS):
            name = first(shape,"*/p:cNvPr")
            if name is not None:
                texts = [item.text or "" for item in shape.xpath("p:txBody/a:p/a:r/a:t | "
                         "a:graphic/a:graphicData/a:tbl//a:t",namespaces=NS)]
                ph = first(shape,"*/p:nvPr/p:ph")
                shapes.append({"id":int(name.get("id")),"name":name.get("name"),
                               "kind":X.QName(shape).localname,"text":" ".join(texts),
                               "placeholder":dict(ph.attrib) if ph is not None else None})
        slides.append({"slide":i,"path":slide,"layout":by_part.get(layout_part),
                       "shapes":shapes,"notes":"\n".join(notes),
                       "content_sha256":fingerprint_tree(package.parts[slide])})
    themes = {part:sha256(data).hexdigest() for part,data in package.parts.items()
              if part.startswith("ppt/theme/") and part.endswith(".xml") and "/_rels/" not in part}
    master_hashes = {part:sha256(package.parts[part]).hexdigest() for part in package.masters()}
    return {"slide_count":len(slides),"slide_size_emu":file_size(package.tree(PRES)),
            "layouts":layouts,"masters":master_hashes,"themes":themes,"slides":slides}


def package_errors(package):
    errors = []
    for name,data in package.parts.items():
        if not name.endswith(".rels"):
            continue
        if name=="_rels/.rels":
            source = ""
        else:
            parent,part = name.rsplit("/_rels/",1)
            source = f"{parent}/{part.removesuffix('.rels')}"
        rels = parse(data)
        ids = Counter(item.get("Id") for item in rels)
        errors.extend(f"{name}: duplicate relationship {rid}" for rid,n in ids.items() if n>1)
        for item in rels:
            if item.get("TargetMode")!="External" and resolve(source,item.get("Target")) not in package.parts:
                errors.append(f"{name}: missing {item.get('Target')}")
    return errors

