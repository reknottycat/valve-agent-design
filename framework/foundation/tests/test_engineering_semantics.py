"""Synthetic boundaries and a reduced, non-authoritative historical screening replay."""
from decimal import Decimal
from itertools import product
from math import sqrt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engineering_semantics import UNKNOWN, evaluate, equivalent, parse, relation, screen_columns


def point(x, unit="MPa"):
    return dict(value=str(x), unit=unit)


def span(lo, hi, unit="MPa", ends="[]"):
    return dict(lo=str(lo), hi=str(hi), unit=unit, ends=ends)


P = dict(quantity="pressure", datum="absolute")
T = dict(quantity="temperature", datum="absolute")
AXES = dict(load=P, ambient=T, grade=dict(choices=["A", "B", "C"]))
LOW = dict(load=span(0, "1.6"), ambient=span(-20, 100, "°C"), grade=["A", "B"])
HIGH = dict(load=span(0, 1), ambient=span(100, 200, "°C", "(]"), grade=["A"])
BASE = {"any": [LOW, HIGH]}


class EngineeringTests(unittest.TestCase):
    def test_point_conversion(self):
        self.assertIs(relation(P, point("1.6"), point(16, "bar")), True)
        self.assertIs(relation(P, point("1.600000001"), point(16, "bar")), False)
        self.assertIs(relation(T, point(-20, "°C"), point("253.15", "K")), True)
        self.assertEqual(relation(T, point(1, "Δ°C"), point(1, "K")), UNKNOWN)
        diff = dict(quantity="temperature_difference", datum="increment")
        self.assertIs(relation(diff, point(-10,"Δ°C"), point(-10,"ΔK")), True)

    def test_unresolved(self):
        for v in [point("NaN"), point(-1), point(1, "K"), point(1,"bars"), point(1,""),
                  dict(value=True, unit="MPa"), span(1, 1, ends="[)"), span(2, 1)]:
            self.assertEqual(relation(P, v, point(1)), UNKNOWN)
        self.assertEqual(relation(dict(P, datum="?"), point(1), point(1)), UNKNOWN)

    def test_interval_oracle(self):
        ranges = []
        for a, b, ends in product(range(4), range(4), ["[]", "[)", "(]", "()"]):
            if a > b or (a == b and ends != "[]"):
                continue
            members = set(range(2*a + int(ends[0]=="("), 2*b + int(ends[1]=="]")))
            ranges.append((span(a,b,ends=ends), span(a*10,b*10,"bar",ends), members))
        for (x,_,u), (_,y,v) in product(ranges, repeat=2):
            for op, truth in [("equal", u==v), ("subset", u<=v), ("overlap", bool(u & v))]:
                self.assertIs(relation(P, x, y, op), truth)

    def test_joint_domain(self):
        for p,t,m in product([0,999,1000,1001,1599,1600,1601],
                             [-20001,-20000,99999,100000,100001,200000,200001], "ABC"):
            expected = ((-20000<=t<=100000 and p<=1600 and m in "AB") or
                        (100000<t<=200000 and p<=1000 and m=="A"))
            ctx = dict(load=point(p,"kPa"), ambient=point(Decimal(t+273150)/1000,"K"), grade=[m])
            self.assertIs(evaluate(AXES, BASE, ctx), expected)
        self.assertEqual(evaluate(AXES, BASE, dict(ctx, grade=["D"])), UNKNOWN)
        self.assertEqual(evaluate(AXES, BASE, {}), UNKNOWN)
        self.assertEqual(evaluate(AXES, BASE, dict(ctx,load=span(1,2))), UNKNOWN)

    def test_rewrite_and_singleton_hole(self):
        first = dict(LOW, ambient=span(-20,30,"°C","[)"))
        last = dict(LOW, grade=["B","A"], ambient=span("303.15","373.15","K"), load=span(0,16,"bar"))
        self.assertEqual(equivalent(AXES, BASE, {"any":[HIGH,last,first]}), (True,None))
        gap = dict(last, ambient=span(30,100,"°C","(]"))
        same, proof = equivalent(AXES, BASE, {"any":[HIGH,gap,first]})
        self.assertIs(same, False)
        self.assertEqual(proof["point"]["ambient"], "6063/20")
        self.assertTrue(proof["before"] and not proof["after"])

    def test_limit_and_invalid_syntax(self):
        axes = {str(i): P for i in range(11)}
        rule = {"any":[dict.fromkeys(axes,span(1,2))]}
        self.assertEqual(equivalent(axes,rule,rule), (UNKNOWN,"CELL_BUDGET"))
        for bad in [{"expr":"custom(x)"}, {"any":[]}, {"any":[dict(LOW, extra=[])]}]:
            self.assertEqual(equivalent(AXES, bad, BASE)[0], UNKNOWN)

    def test_new_product_and_local_units(self):
        spec = dict(quantity="local.energy",datum="usable", source="synthetic-table-v1",
                    units={"local.Wh":"1","local.kWh":"1000"})
        rule = {"any":[dict(capacity=span(1,2,"local.kWh"), voltage=span(10,15,"V"))]}
        axes = dict(capacity=spec, voltage=dict(quantity="voltage",datum="terminal"))
        ctx = dict(capacity=point(1500,"local.Wh"), voltage=point(12000,"mV"))
        self.assertIs(evaluate(axes,rule,ctx), True)
        for units in [{"V":"1"}, {"local.kWh":"-1"}, {"local.kWh":"2"}]:
            self.assertEqual(evaluate(dict(axes,capacity=dict(spec, units=units)),rule,ctx), UNKNOWN)
        bad = dict(P,units={"MPa":"1"},source="override")
        self.assertEqual(relation(bad,point(1),point(1)), UNKNOWN)

    def test_uncertainty_crosses_limit(self):
        bounds = span(0, "1.6")
        values = {"measurement":span("1.59","1.61"), "other":point(1)}
        result = screen_columns(P,values,bounds,"measurement")
        self.assertEqual(result["result"],UNKNOWN)
        self.assertEqual(result["status"],"HOLD")
        self.assertIs(screen_columns(P,values,bounds,"other")["result"],True)

    def test_a05_column_switch_keeps_hold(self):
        # Reduced A05 regression. Fixed scenario chosen to reproduce the historical
        # rounded screening pair. No tolerance, source priority or release inferred.
        length = dict(quantity="length",datum="free")
        ratio = dict(quantity="ratio",datum="dry")
        def squeeze(d, w, unit):
            d, w = [float(parse(length,point(x,unit))[0]) for x in (d,w)]
            section = w * sqrt((d + w) / 216.05)
            return point(format(100*(1 - 4.65 / section), ".12f"), "%")
        cols = {"inch":squeeze("8.175","0.205","in"), "metric":squeeze("207.65","5.20","mm")}
        self.assertEqual([round(float(v["value"]),5) for v in cols.values()], [10.02877,9.90723])
        result = screen_columns(ratio,cols,span(10,100,"%"))
        self.assertEqual(result["columns"], {"inch":True, "metric":False})
        self.assertEqual((result["status"],result["result"]), ("HOLD",UNKNOWN))
        self.assertIs(result["engineering_release"], False)
        self.assertIs(screen_columns(ratio,cols,span(11,100,"%"))["result"], False)
        self.assertEqual(screen_columns(ratio,cols,span(10,100,"%"),"missing")["result"], UNKNOWN)
