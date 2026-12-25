"""Offline comparison using the real workflow scheduler and scripted responders."""
import json
from time import perf_counter
from xml.etree import ElementTree as ET

from . import designer, examples, skills
from .i18n import korean, tr
from .workflow import Workflow


def _example():
    directory = examples.ROOT / ("ko" if korean() else "")
    design = designer.parse((directory / "chart-comparison.json").read_bytes())
    designer.validate(design)
    return design


def _draw(data):
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 360 180")
    ET.SubElement(svg, "rect", width="360", height="180", fill="white")
    plot = ET.SubElement(svg, "g", fill="#193246", **{"font-family": "sans-serif", "font-size": "14"})
    for tick in (0, 10, 20, 30):
        x = str(40 + tick * 10)
        ET.SubElement(plot, "line", x1=x, x2=x, y1="24", y2="130", stroke="#cdd8df")
        ET.SubElement(plot, "text", x=x, y="18", **{"text-anchor": "middle"}).text = str(tick)
    ET.SubElement(plot, "text", x="12", y="18", id="units").text = data["unit"]
    for i, (label, value) in enumerate(zip(data["labels"], data["values"])):
        row = ET.SubElement(plot, "g", transform=f"translate(0 {30 + i * 35})")
        ET.SubElement(row, "text", x="12", y="17").text = label
        ET.SubElement(row, "rect", x="40", width=str(value * 10), height="24", fill="#146b79")
        ET.SubElement(row, "text", x=str(48 + value * 10), y="17").text = str(value)
    ET.SubElement(plot, "text", x="12", y="165", id="source").text = data["source"]
    return ET.tostring(svg, encoding="unicode")


def _checks(svg, data):
    # Read the visible artifact, including the encoded lengths (10 px per ms).
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return dict(values=False, units=False, source=False)
    rows = root.findall("./{*}g/{*}g")
    expected = list(zip(data["labels"], data["values"]))
    return {
        "values": len(rows) == len(expected) and all(
            [node.text for node in row.findall("{*}text")] == [label, str(value)]
            and [bar.get("width") for bar in row.findall("{*}rect")] == [str(10 * value)]
            for row, (label, value) in zip(rows, expected)
        ),
        "units": root.findtext(".//{*}text[@id='units']") == data["unit"],
        "source": root.findtext(".//{*}text[@id='source']") == data["source"],
    }


def _run(design, data, route):
    start = perf_counter()
    path = ["analyst"]
    if route["kind"] == "handoff":
        path.append(route["target"])
    workflow = Workflow(design, path, "sequential")
    job = dict(input=json.dumps(data, ensure_ascii=False), steps=[], running_agents=[], partial={}, route=route)

    def respond(agent, message, cancel, publish):
        payload, _, instruction = message.partition("\n\n")
        if agent == "analyst" and route["kind"] == "handoff":
            output = payload
        else:
            if agent == "analyst":
                selected = skills.plan(design, agent, route)
                if not instruction or instruction != skills.instruction(design, selected):
                    raise ValueError("Missing chart procedure")
            output = _draw(json.loads(payload))
        return dict(agent=agent, output=output)

    workflow.run(job, respond, lambda: False, lambda _: None)
    elapsed = (perf_counter() - start) * 1000
    svg = job["steps"][-1]["output"]
    return dict(choice=route["kind"], agents=[step["agent"] for step in job["steps"]],
                svg=svg, checks=_checks(svg, data), elapsed_ms=round(elapsed, 3),
                model_calls=0, tokens=0)


def compare():
    design = _example()
    data = dict(labels=["A", "B", "C"], values=[12, 25, 18], unit="ms",
                source=tr("Source · Synthetic latency sample 01", "출처 · 합성 지연 시간 표본 01"))
    return dict(input=data, runs=[
        _run(design, data, dict(kind="skill", skill="chart")),
        _run(design, data, dict(kind="handoff", target="chart-agent")),
    ])
