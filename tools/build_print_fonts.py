"""Make the static font files the résumé prints with (public/assets/fonts/print/).

Chrome embeds variable fonts in a PDF as Type 3 fonts, one drawn glyph at a time, which text extractors read
unreliably. Static instances of the same fonts embed as TrueType (CID) fonts. Built with fontTools 4.57.0
and brotli 1.2.0; other versions may write different bytes.
"""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONTS = Path(__file__).resolve().parents[1] / "public/assets/fonts"
STYLE = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
# The weights the résumé uses in print: text, bold, labels and dates, headings.
WEIGHTS = {"inter": ("Inter", 400, 600, 700), "space-grotesk": ("Space Grotesk", 600),
           "jetbrains-mono": ("JetBrains Mono", 500, 600)}

for name, (family, *weights) in WEIGHTS.items():
    for weight in weights:
        font = instantiateVariableFont(TTFont(FONTS / f"{name}.woff2", recalcTimestamp=False), {"wght": weight})
        style = STYLE[weight]
        for record in list(font["name"].names):
            if record.nameID in (1, 2, 3, 4, 6, 16, 17):
                font["name"].removeNames(nameID=record.nameID)
        ribbi = style in ("Regular", "Bold")
        for name_id, value in {1: family if ribbi else f"{family} {style}", 2: style if ribbi else "Regular",
                               3: f"{family.replace(' ', '')}-{style};print", 4: f"{family} {style}",
                               6: f"{family.replace(' ', '')}-{style}", 16: family, 17: style}.items():
            font["name"].setName(value, name_id, 3, 1, 0x409)
        font["OS/2"].usWeightClass = weight
        # Inter draws U+2019 and U+02BC with one glyph, and Chrome maps that glyph back to U+02BC, so extractors
        # returned "companyʼs". The résumé never uses U+02BC.
        for table in font["cmap"].tables:
            table.cmap.pop(0x02BC, None)
        out = FONTS / "print" / f"{name}-{weight}.woff2"
        out.parent.mkdir(exist_ok=True)
        font.save(out)
        print(f"{out.relative_to(FONTS.parents[2])}: {out.stat().st_size} bytes")
