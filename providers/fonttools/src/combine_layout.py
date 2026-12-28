"""Make two fonts alike before their tables are joined, so that text keeps the spacing and shapes it had."""
import copy
import unicodedata

from fontTools.otlLib import builder as layout
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import otTables

RIGHTS = (0, 7, 13)     # copyright, trademark and licence, which a combined font has to keep from both


def _lang_systems(script):
    return [s for s in (script.DefaultLangSys, *(r.LangSys for r in script.LangSysRecord)) if s]


def kerning_to_gpos(font):
    """Old fonts keep kerning in a table of its own, which programs skip once a font has kerning in GPOS."""
    if "kern" not in font:
        return
    has_kerning = "GPOS" in font and font["GPOS"].table.FeatureList and any(
        record.FeatureTag == "kern" for record in font["GPOS"].table.FeatureList.FeatureRecord)
    pairs = {}
    if not has_kerning:
        known = set(font.getGlyphOrder())
        for table in font["kern"].kernTables:
            if getattr(table, "kernTable", None) and getattr(table, "coverage", 1) & 0b111 == 1:  # plain, horizontal
                for pair, value in table.kernTable.items():
                    if value and known.issuperset(pair):
                        pairs[pair] = pairs.get(pair, 0) + value
    del font["kern"]
    if not pairs:
        return
    if "GPOS" not in font or not font["GPOS"].table.ScriptList or not font["GPOS"].table.LookupList:
        table = otTables.GPOS()
        table.Version = 0x00010000
        table.ScriptList, table.FeatureList = otTables.ScriptList(), otTables.FeatureList()
        table.LookupList = otTables.LookupList()
        table.FeatureList.FeatureRecord, table.LookupList.Lookup = [], []
        system = otTables.LangSys()
        system.LookupOrder, system.ReqFeatureIndex, system.FeatureIndex = None, 0xFFFF, []
        record = otTables.ScriptRecord()
        record.ScriptTag, record.Script = "DFLT", otTables.Script()
        record.Script.DefaultLangSys, record.Script.LangSysRecord = system, []
        table.ScriptList.ScriptRecord = [record]
        font["GPOS"] = newTable("GPOS")
        font["GPOS"].table = table
    table = font["GPOS"].table
    values = {pair: (layout.buildValue({"XAdvance": value}), None) for pair, value in pairs.items()}
    table.LookupList.Lookup.append(layout.buildLookup(
        layout.buildPairPosGlyphs(values, font.getReverseGlyphMap()), flags=8))     # 8: look past accents
    feature = otTables.FeatureRecord()
    feature.FeatureTag, feature.Feature = "kern", otTables.Feature()
    feature.Feature.FeatureParams, feature.Feature.LookupListIndex = None, [len(table.LookupList.Lookup) - 1]
    table.FeatureList.FeatureRecord.append(feature)
    for record in table.ScriptList.ScriptRecord:
        for system in _lang_systems(record.Script):
            system.FeatureIndex.append(len(table.FeatureList.FeatureRecord) - 1)
            system.FeatureCount = len(system.FeatureIndex)
    # Trimming a font reads these counts, which are otherwise only set when it is saved.
    feature.Feature.LookupCount = 1
    table.FeatureList.FeatureCount = len(table.FeatureList.FeatureRecord)
    table.LookupList.LookupCount = len(table.LookupList.Lookup)
    table.ScriptList.ScriptCount = len(table.ScriptList.ScriptRecord)


def _simplify_layout(font, keep_labels):
    """Put layout rules in the form the merger accepts."""
    for tag in ("GSUB", "GPOS"):
        if tag not in font:
            continue
        table = font[tag].table
        if not (table.ScriptList and table.FeatureList and table.LookupList):
            del font[tag]
            continue
        if getattr(table, "FeatureVariations", None):
            table.FeatureVariations, table.Version = None, 0x00010000
        features = table.FeatureList.FeatureRecord
        always_on = {}
        for record in table.ScriptList.ScriptRecord:
            for system in _lang_systems(record.Script):
                required, system.ReqFeatureIndex = system.ReqFeatureIndex, 0xFFFF
                if required == 0xFFFF:
                    continue
                if required not in always_on:   # the merger refuses required features; these are never off either
                    always_on[required] = len(features)
                    feature = otTables.FeatureRecord()
                    feature.FeatureTag = "ccmp" if tag == "GSUB" else "mark"
                    feature.Feature = copy.deepcopy(features[required].Feature)
                    features.append(feature)
                system.FeatureIndex.append(always_on[required])
        if not keep_labels:
            for record in features:
                record.Feature.FeatureParams = None     # these point at names in the font they came from


def _share_scripts(fonts):
    """Give both fonts rules for the same scripts and languages.

    Text uses the rules of its own script if the font has them, otherwise the default ones. A Latin font with only
    default rules would lose its kerning as soon as the other font brings rules for Latin."""
    for tag in ("GSUB", "GPOS"):
        lists = [font[tag].table.ScriptList for font in fonts if tag in font]
        if len(lists) < 2:
            continue
        languages = {}
        for scripts in lists:
            for record in scripts.ScriptRecord:
                languages.setdefault(record.ScriptTag, set()).update(
                    r.LangSysTag for r in record.Script.LangSysRecord)
        for scripts in lists:
            own = {record.ScriptTag: record.Script for record in scripts.ScriptRecord}
            fallback = next((own[t] for t in ("DFLT", "dflt", "latn") if t in own), None)
            for script_tag, wanted in languages.items():
                if script_tag not in own:
                    if fallback is None:
                        continue
                    record = otTables.ScriptRecord()
                    record.ScriptTag, record.Script = script_tag, otTables.Script()
                    record.Script.DefaultLangSys = copy.deepcopy(fallback.DefaultLangSys)
                    record.Script.LangSysRecord = []
                    scripts.ScriptRecord.append(record)
                    own[script_tag] = record.Script
                script = own[script_tag]
                for language in sorted(wanted - {r.LangSysTag for r in script.LangSysRecord}):
                    if script.DefaultLangSys:
                        record = otTables.LangSysRecord()
                        record.LangSysTag, record.LangSys = language, copy.deepcopy(script.DefaultLangSys)
                        script.LangSysRecord.append(record)
                script.LangSysRecord.sort(key=lambda r: r.LangSysTag)
            scripts.ScriptRecord.sort(key=lambda r: r.ScriptTag)


def _share_accents(fonts):
    """Without a list of its accents a font leaves that to the program, which stops looking once the other has one."""
    def classes(font):
        found = getattr(font["GDEF"].table, "GlyphClassDef", None) if "GDEF" in font else None
        return found.classDefs if found else None

    if not any(map(classes, fonts)):
        return
    for font in fonts:
        if classes(font):
            continue
        if "GDEF" not in font:
            font["GDEF"] = newTable("GDEF")
            font["GDEF"].table = table = otTables.GDEF()
            table.Version = 0x00010000
            table.AttachList = table.LigCaretList = table.MarkAttachClassDef = None
        found = font["GDEF"].table.GlyphClassDef = otTables.GlyphClassDef()
        found.classDefs = {name: 3 if unicodedata.category(chr(code)) == "Mn" else 1
                           for code, name in font.getBestCmap().items()}


def _tops(font):
    """The highest point of every glyph, 0 for an empty one."""
    return {name: getattr(font["glyf"][name], "yMax", 0) for name in font.getGlyphOrder()}


def origins(font):
    """The height each glyph hangs from in vertical text, or None for a font without vertical text."""
    if "vmtx" not in font or "vhea" not in font:
        return None
    if "VORG" in font:
        return {name: font["VORG"][name] for name in font.getGlyphOrder()}
    if "glyf" not in font:
        return dict.fromkeys(font.getGlyphOrder(), font["OS/2"].sTypoAscender)
    return {name: font["vmtx"][name][1] + top for name, top in _tops(font).items()}


def hang(font, heights):
    """Let each glyph hang where it did before it was redrawn, which can move its highest point a little."""
    if heights:
        metrics = font["vmtx"].metrics
        for name, top in _tops(font).items():
            metrics[name] = metrics[name][0], heights[name] - top


def _share_vertical(fonts):
    """Vertical text needs a height for every glyph, so a font without them gets one em each."""
    vertical = next((font for font in fonts if "vmtx" in font and "vhea" in font), None)
    for font in fonts:
        if vertical is None or ("vmtx" in font and "vhea" in font):
            continue
        em, ascent = font["head"].unitsPerEm, vertical["OS/2"].sTypoAscender
        font["vhea"], font["vmtx"] = copy.deepcopy(vertical["vhea"]), newTable("vmtx")
        font["vmtx"].metrics = {name: (em, ascent - top) for name, top in _tops(font).items()}


def prepare(main, added):
    """Call this when both fonts have the same kind of outlines and size."""
    fonts = [main, added]
    for font in fonts:
        _simplify_layout(font, keep_labels=font is main)
    _share_scripts(fonts)
    _share_accents(fonts)
    _share_vertical(fonts)


def sort_features(font):
    """Features are listed by name in a font; the merger puts the ones of the second font at the end."""
    for tag in ("GSUB", "GPOS"):
        if tag not in font:
            continue
        table = font[tag].table
        records = table.FeatureList.FeatureRecord
        order = sorted(range(len(records)), key=lambda i: records[i].FeatureTag)
        table.FeatureList.FeatureRecord = [records[i] for i in order]
        place = {old: new for new, old in enumerate(order)}
        for record in table.ScriptList.ScriptRecord:
            for system in _lang_systems(record.Script):
                system.FeatureIndex = sorted(place[i] for i in system.FeatureIndex)


def rights(*fonts):
    """Collect each language before subsetting drops non-English names."""
    notices = {}
    for font in fonts:
        for record in font["name"].names:
            if record.nameID not in RIGHTS:
                continue
            text = record.toUnicode(errors="replace").strip()
            if text:
                key = record.nameID, record.platformID, record.platEncID, record.langID
                texts = notices.setdefault(key, [])
                if text not in texts:
                    texts.append(text)
    return notices
