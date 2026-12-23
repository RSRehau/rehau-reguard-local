"""Parse only settings exposed read-only by the integration."""
from html.parser import HTMLParser
import math
import re

NUM = set("presflow presvol prestime absflow absvol abstime deactime amtime".split())
SELECT = {"deact":{"0","1","2"}, "amreact":{"0","1"}, "amchange":{"0","1"}}
KEYS = NUM | set(SELECT)

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}
        self.seen = set()
        self.duplicates = set()
        self.current = None
        self.options = []

    def record(self, key, value):
        if key in self.seen:
            self.duplicates.add(key)
        self.seen.add(key)
        self.values[key] = value

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        k = a.get("name")
        if tag == "input" and k in NUM:
            self.record(k,a.get("value"))
        elif tag == "select":
            self.current = k if k in SELECT else None
            self.options = []
        elif tag == "option" and self.current:
            self.options.append((a.get("value"),"selected" in a,"disabled" in a))

    def handle_endtag(self, tag):
        if tag != "select" or not self.current:
            return
        k = self.current
        actual = [v for v,_,disabled in self.options if not disabled]
        selected = [v for v,s,disabled in self.options if s and not disabled]
        value = selected[0] if set(actual) == SELECT[k] and len(actual) == len(set(actual)) and len(selected)==1 else None
        self.record(k,value)
        self.current = None
        self.options = []

def parse(html):
    p=Parser()
    p.feed(html)
    p.close()
    out={}
    for k,v in p.values.items():
        if k in p.duplicates or v is None:
            continue
        if k in NUM:
            if not isinstance(v,str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",v):
                continue
            try:
                n=float(v)
                if not math.isfinite(n):
                    continue
                v=int(n) if n.is_integer() else n
            except (ValueError,OverflowError):
                continue
        out[k]=v
    return out,sorted(KEYS-out.keys())
