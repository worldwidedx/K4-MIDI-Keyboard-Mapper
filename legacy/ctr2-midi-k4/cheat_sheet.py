"""Describe a CTR2 profile and render a print-friendly PDF."""

import io
import re
from decimal import Decimal
from itertools import groupby
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import CondPageBreak, LongTable, Paragraph, SimpleDocTemplate, TableStyle

import bridge


EXACT = {
    "@ANTHEM": "Play The Star-Spangled Banner through the K4 speaker, then restore the radio mode",
    "@BW-": "Narrow the receive filter", "@BW+": "Widen the receive filter",
    "@NR-": "Decrease noise reduction", "@NR+": "Increase noise reduction",
    "@PC-": "Decrease RF output power", "@PC+": "Increase RF output power",
    "@KS-": "Slow the CW keyer by 1 WPM", "@KS+": "Speed up the CW keyer by 1 WPM",
    "@SPAN-": "Zoom in on the panadapter", "@SPAN+": "Zoom out on the panadapter",
    "UP": "Tune VFO A up one step", "DN": "Tune VFO A down one step",
    "UPB": "Tune VFO B up one step", "DNB": "Tune VFO B down one step",
    "TX": "Enter transmit", "RX": "Return to receive",
    "TQX": "Read whether the radio is transmitting",
    "FT/": "Toggle split operation", "FT0": "Disable split operation", "FT1": "Enable split operation",
    "PCX": "Read RF output power", "SP0": "Stop the spotting tone",
    "SP1": "Play the spotting tone", "SP2": "Play the spotting tone and mute receive audio",
    "SP3": "Automatically spot the signal",
    "PB0": "Stop DVR playback or recording", "RC": "Clear the RIT/XIT offset",
    "AB0": "Copy VFO A frequency to VFO B", "AB1": "Copy VFO B frequency to VFO A",
    "AB2": "Swap VFO A and B frequencies", "DA0": "Stop the current audio operation",
    "VT\\": "Toggle coarse tuning", "VT$\\": "Toggle coarse tuning on VFO B",
    "AG0": "Mute main receiver audio", "AG$0": "Mute subreceiver audio",
    "TU0": "Stop tuning", "TU1": "Start tuning", "TU2": "Start low-power tuning",
    "TU3": "Start automatic antenna tuning", "TU4": "Run extended antenna tuner search",
}
SWITCHES = {
    16: "Toggle TUNE", 30: "Toggle PTT (XMIT)", 32: "Toggle the noise blanker",
    40: "Start automatic antenna tuning", 41: "Switch between VFO A and B",
    42: "Toggle the spotting tone", 44: "Toggle VFO B setup", 50: "Toggle VOX",
    54: "Toggle RIT", 62: "Toggle noise reduction", 72: "Copy VFO A to VFO B",
    73: "Change the tuning rate", 74: "Toggle XIT", 131: "Toggle low-power tuning",
    134: "Toggle QSK", 144: "Toggle the audio peaking filter", 145: "Toggle split operation",
}
MODES = ("", "LSB", "USB", "CW", "FM", "AM", "DATA", "CW reverse", "", "DATA reverse")
FORMATS = {
    "wheelA": "Wheel A", "wheelB": "Wheel B", "wheelB-r": "Wheel B reversed",
    "sliderA": "Slider A", "sliderB": "Slider B", "button": "MIDI Button",
}
GET_NAMES = {
    "FA": "VFO A frequency", "FB": "VFO B frequency", "MD": "operating mode",
    "AG": "main receiver volume", "AG$": "subreceiver volume", "BW": "filter bandwidth",
    "KS": "CW keyer speed", "CW": "CW pitch", "PC": "RF output power",
    "BN": "band", "TQ": "transmit status", "RT": "RIT status", "XT": "XIT status",
    "#SPN": "panadapter span", "IF": "radio status",
}
TOGGLES = {
    "AG": "receiver mute", "RT": "RIT", "XT": "XIT", "NR": "noise reduction",
    "NRS": "spectral noise reduction", "NB": "the noise blanker", "NM": "manual notch",
    "NA": "automatic notch", "RA": "the attenuator", "LK": "VFO lock", "TS": "TX Test mode",
    "VX": "VOX", "AP": "the audio peaking filter", "SB": "the subreceiver",
}


def frequency(mhz):
    return format(mhz.normalize(), "f") + " MHz"


def describe_command(command):
    code = command.upper()
    if code in EXACT:
        return EXACT[code]
    if code in GET_NAMES:
        return "Read " + GET_NAMES[code]
    switch = re.fullmatch(r"SW(\d{1,3})", code)
    if switch and int(switch[1]) in SWITCHES:
        return SWITCHES[int(switch[1])]
    playback = re.fullmatch(r"PB([1-8])", code)
    if playback:
        return "Play DVR message " + playback[1]
    morse = re.fullmatch(r"KY([ WR])(.+)", command, re.IGNORECASE)
    if morse:
        action = {" ": "Send", "W": "Send and wait for completion", "R": "Send or repeat"}[morse[1].upper()]
        return action + " in CW/data: " + morse[2].strip()
    antenna = re.fullmatch(r"AN([1-3])", code)
    if antenna:
        return "Select transmit antenna " + antenna[1]
    toggle = re.fullmatch(r"([A-Z]+)(\$?)/", code)
    if toggle:
        label, sub = toggle.groups()
        target = " on VFO B" if sub else ""
        if label == "VT":
            return "Change the tuning rate" + target
        if label == "MD":
            return "Toggle between the two most recent operating modes" + target
        if label in TOGGLES:
            return "Toggle " + TOGGLES[label] + target
    step = re.fullmatch(r"(AG|BN|MD|NR|NRS)(\$?)([+-])(\d{1,3})?", code)
    if step:
        label, sub, sign, count = step.groups()
        target = " on VFO B" if sub else ""
        if label in ("BN", "MD") and count is None:
            subject = "band" if label == "BN" else "operating mode"
            return "Select the " + ("next " if sign == "+" else "previous ") + subject + target
        if label in ("AG", "NR", "NRS") and (label == "AG" or count is None):
            subject = {"AG": "receiver volume", "NR": "noise reduction",
                       "NRS": "spectral noise reduction"}[label]
            return ("Increase " if sign == "+" else "Decrease ") + subject + target + (
                " by " + str(int(count)) + " steps" if count is not None else "")
    offset = re.fullmatch(r"(RU|RD)(\$?)", code)
    if offset:
        return "Move the RIT/XIT offset " + ("up" if offset[1] == "RU" else "down") + (
            " on VFO B" if offset[2] else "")
    boolean = re.fullmatch(r"(RT|XT|LK|TS|SB)(\$?)([01])", code)
    if boolean:
        label, sub, value = boolean.groups()
        return ("Enable " if value == "1" else "Disable ") + TOGGLES[label] + (" on VFO B" if sub else "")
    mode = re.fullmatch(r"MD(\$?)([1-79])", code)
    if mode:
        return "Set " + ("VFO B" if mode[1] else "VFO A") + " mode to " + MODES[int(mode[2])]
    tune = re.fullmatch(r"(FA|FB)(\d{1,11})", code)
    if tune:
        digits = tune[2]
        divisor = 1 if len(digits) <= 2 else (1000 if len(digits) <= 5 else 1_000_000)
        return "Set VFO " + tune[1][1] + " to " + frequency(Decimal(digits) / divisor)
    power = re.fullmatch(r"PC(\d{3})([LHX]?)", code)
    if power:
        unit = "mW" if power[2] == "X" else "W"
        value = int(power[1]) if power[2] == "H" else Decimal(power[1]) / 10
        return "Set RF output power to {} {}".format(value, unit)
    setting = re.fullmatch(r"(KS|CW|BW|AG|#SPN)(\$?)(\d{1,6})", code)
    if setting:
        label, sub, raw = setting.groups()
        value = int(raw)
        if label == "KS" and len(raw) == 3 and not sub:
            return "Set the CW keyer speed to {} WPM".format(value)
        if label == "CW" and len(raw) == 2 and not sub:
            return "Set the CW pitch to {} Hz".format(value * 10)
        if label == "BW" and len(raw) == 4:
            return "Set the {}filter width to {} Hz".format("VFO B " if sub else "", value * 10)
        if label == "AG" and len(raw) == 3:
            return "Set the {} volume to level {}".format("subreceiver" if sub else "main receiver", value)
        if label == "#SPN":
            span = Decimal(value) if len(raw) <= 3 else Decimal(value) / 1000
            return "Set the {}panadapter span to {} kHz".format("VFO B " if sub else "", format(span, "f"))
    return "Custom CAT command (see code)"


def describe_macro(macro):
    commands = [command for command in macro.split(";") if command]
    for command, group in groupby(commands):
        count = len(list(group))
        description = describe_command(command)
        yield description + (" ({} times)".format(count) if count > 1 else "")


def render_pdf(profile, paper="letter"):
    bridge.decode_profile(profile)
    if paper not in ("letter", "a4"):
        raise ValueError("Choose Letter or A4 paper.")
    pagesize = A4 if paper == "a4" else letter
    buffer = io.BytesIO()
    name = str(profile.get("name") or "CTR2-MIDI")[:80]
    extended = profile["button_mode"] == "extended"
    doc = SimpleDocTemplate(buffer, pagesize=pagesize, leftMargin=38, rightMargin=38,
                            topMargin=44, bottomMargin=38, title=name + " - CTR2-MIDI Cheat Sheet")
    ink, muted = colors.HexColor("#18251f"), colors.HexColor("#4b5a51")
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=ink)
    subtitle = ParagraphStyle("subtitle", fontSize=10, leading=13, textColor=muted, spaceAfter=10)
    section = ParagraphStyle("section", fontName="Helvetica-Bold", fontSize=12, leading=15,
                             textColor=ink, spaceBefore=9, spaceAfter=4, keepWithNext=True)
    label = ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=ink)
    body = ParagraphStyle("body", fontSize=9.2, leading=11.5, textColor=ink)
    code = ParagraphStyle("code", fontName="Courier-Bold", fontSize=8, leading=9.2,
                          textColor=muted, spaceBefore=2)
    small = ParagraphStyle("small", fontSize=8, leading=10, textColor=muted)
    absent = ParagraphStyle("absent", fontName="Helvetica-Oblique", parent=small)

    def mapping_cell(value):
        if not value:
            return Paragraph("Unassigned", absent)
        descriptions = list(describe_macro(value))
        lines = [Paragraph(escape(description), body) for description in descriptions]
        lines.append(Paragraph(escape(value.replace(";", "; ").rstrip()), code))
        return lines

    def table(headers, rows):
        data = [[Paragraph(escape(text), label) for text in headers]] + rows
        block = LongTable(data, colWidths=[107, (doc.width - 107) / 2, (doc.width - 107) / 2],
                          repeatRows=1, splitByRow=1, splitInRow=1, hAlign="LEFT")
        block.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf2ed")),
            ("LINEBELOW", (0, 0), (-1, 0), .7, colors.HexColor("#849c8a")),
            ("LINEBELOW", (0, 1), (-1, -1), .35, colors.HexColor("#d1dad3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return block

    def footer(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(muted)
        canvas.drawString(document.leftMargin, 22, "CTR2-MIDI  /  K4 CAT Mapper")
        canvas.drawRightString(pagesize[0] - document.rightMargin, 22, str(document.page))
        if document.page > 1:
            canvas.drawString(document.leftMargin, pagesize[1] - 25, name)

    story = [Paragraph("CTR2-MIDI Cheat Sheet", title),
             Paragraph(escape(name) + " &nbsp; | &nbsp; " + ("Extended" if extended else "Normal") + " BTN mode",
                       subtitle)]
    story.append(Paragraph("Encoder", section))
    encoder_rows = []
    for index in range(8):
        cc = 100 + index
        setting = profile["knobs"].get(str(cc), {})
        bank = "Home" if index < 2 else "Mode {}".format(index // 2)
        gesture = "Press + turn" if index % 2 else "Turn"
        detail = "CC {} / {}".format(cc, FORMATS.get(setting.get("format"), "Unassigned"))
        encoder_rows.append([
            [Paragraph(bank + " / " + gesture, label), Paragraph(detail, small)],
            mapping_cell(setting.get("ccw", "")), mapping_cell(setting.get("cw", "")),
        ])
    story.append(table(("Control", "Counterclockwise", "Clockwise"), encoder_rows))

    buttons = profile["buttons"]
    empty = []
    for index in range(4 if extended else 1):
        bank = ("Home" if index == 0 else "Mode {}".format(index)) if extended else "All modes"
        short = index * 6 + 1
        long = short + (24 if extended else 10)
        bank_values = [(buttons.get(str(short + offset), ""), buttons.get(str(long + offset), ""))
                       for offset in range(6)]
        if not any(first or second for first, second in bank_values):
            empty.append(bank)
            continue
        story.extend([CondPageBreak(70), Paragraph("Buttons / " + bank, section)])
        rows = [[Paragraph("Button {}".format(number), label), mapping_cell(first), mapping_cell(second)]
                for number, (first, second) in enumerate(bank_values, 1)]
        story.append(table(("Control", "Short press", "Long press"), rows))
    if empty:
        story.append(Paragraph("Unassigned button banks", section))
        story.append(Paragraph(", ".join(empty), body))
    keyboard = bridge.validate_keyboard(profile.get("keyboard", bridge.DEFAULT_KEYBOARD))
    story.extend([CondPageBreak(70), Paragraph("USB keyboard", section)])
    rows = [[Paragraph(key, label), Paragraph(escape(keyboard[key]["label"]), body),
             mapping_cell(keyboard[key]["cat"])] for key in keyboard]
    story.append(table(("Key", "Label", "CAT macro"), rows) if rows else Paragraph("No keyboard shortcuts assigned.", body))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
