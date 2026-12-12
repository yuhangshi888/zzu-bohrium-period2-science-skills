"""Estimate speaking time and select whole, source-checked variants without cutting words."""
from fractions import Fraction
import math
import re

HAN=re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
LEXEME=re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:[’'-][^\W\d_]+)*",re.UNICODE)

def choice_seconds(script,transition,rule,pause):
    spoken=script+" "+transition
    chars=len(HAN.findall(spoken))
    words=len(LEXEME.findall(HAN.sub(" ",spoken)))
    wpm=rule.get("words_per_minute")
    cpm=rule.get("han_per_minute")
    if (type(wpm) is not int or type(cpm) is not int or wpm<=0 or cpm<=0
            or type(pause) is not int or pause<0 or not (words+chars)):
        raise ValueError("Provide speech, positive rates and nonnegative pause seconds")
    seconds=math.ceil(Fraction(words*60,wpm)+Fraction(chars*60,cpm))+pause
    return dict(estimated_seconds=seconds,han=chars,words=words,pause_seconds=pause)

def select(pages,rule,available,lows,highs,weights):
    # Multiple-choice knapsack. Each page must receive a complete script.
    # Optimize priority-weighted retention of author-supplied long versions.
    states={0:(Fraction(0),[])}
    for i,page in enumerate(pages):
        note=page.get("notes")
        if not isinstance(note,dict) or not str(note.get("explain") or "").strip():
            raise ValueError(f"Slide {i+1} needs a written speaking script")
        variants=[]
        for key in ("explain","short"):
            if not str(note.get(key) or "").strip():continue
            counts=choice_seconds(note[key],note.get("transition",""),rule,note.get("pause_seconds",0))
            need=max(lows[i],counts["estimated_seconds"])
            if need<=highs[i]:
                variants.append((need,weights[i] if key=="explain" else Fraction(0),dict(variant=key,**counts)))
        updated={}
        for used,(benefit,prior) in states.items():
            for seconds,reward,item in variants:
                duration=used+seconds
                if duration>available:continue
                if duration not in updated or updated[duration][0]<benefit+reward:
                    updated[duration]=(benefit+reward,prior+[item])
        if not updated:
            raise ValueError(f"No complete speech fits through slide {i+1}. Shorten a script without removing its scope.")
        states=updated
    used=max(states,key=lambda dur:(states[dur][0],-dur))
    selected=states[used][1]
    for i,(p,row) in enumerate(zip(pages,selected)):
        note=p["notes"]
        note["explain"]=note[row["variant"]]
        note.pop("short",None)
        lows[i]=max(lows[i],row["estimated_seconds"])
    return selected
