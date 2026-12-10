"""Fill the engineering document template with content, keeping its formatting.

Usage: python make_doc.py <template.docx> <content.py> <out.docx>
content.py defines HEADER, TITLE, DATE (day, suffix, rest) and BLOCKS, a list of
('h', text) section headings, ('p', text) body paragraphs and ('b', text) bullets.
"""
import re
import runpy
import shutil
import sys
import zipfile
from xml.sax.saxutils import escape

tpl, content_file, out = sys.argv[1:4]
c = runpy.run_path(content_file)

TNR = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'


def run(text, extra=''):
    return f'<w:r><w:rPr>{TNR}{extra}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def title(t):
    return (f'<w:p><w:pPr><w:jc w:val="center"/><w:rPr>{TNR}<w:sz w:val="18"/></w:rPr></w:pPr>'
            + run(t, '<w:b/><w:sz w:val="28"/>') + '</w:p>')


def date(day, suffix, rest):
    i = '<w:i/><w:sz w:val="24"/>'
    return (f'<w:p><w:pPr><w:jc w:val="center"/><w:rPr>{TNR}{i}</w:rPr></w:pPr>'
            + run(day, i) + run(suffix, i + '<w:vertAlign w:val="superscript"/>') + run(rest, i) + '</w:p>')


def heading(t):
    return (f'<w:p><w:pPr><w:keepNext/><w:rPr>{TNR}</w:rPr></w:pPr>'
            '<w:r><w:rPr><w:b/><w:sz w:val="28"/></w:rPr><w:br/></w:r>'
            + run(t, '<w:b/><w:sz w:val="28"/>') + '</w:p>')


def body(t):
    return (f'<w:p><w:pPr><w:jc w:val="both"/><w:rPr>{TNR}<w:sz w:val="24"/></w:rPr></w:pPr>'
            + run(t, '<w:sz w:val="24"/>') + '</w:p>')


def bullet(t):
    return (f'<w:p><w:pPr><w:pStyle w:val="ListBullet"/><w:jc w:val="both"/><w:rPr>{TNR}<w:sz w:val="24"/></w:rPr></w:pPr>'
            + run(t, '<w:sz w:val="24"/>') + '</w:p>')


z = zipfile.ZipFile(tpl)
files = {i.filename: z.read(i.filename) for i in z.infolist()}

doc = files['word/document.xml'].decode('utf8')
a = doc.index('<w:body>') + len('<w:body>')
b = doc.index('<w:sectPr')
EMU = 914400
images = []


def image(path, width_in):
    """Centred picture paragraph, kept with the caption that follows it."""
    import os
    import struct
    n = len(images) + 1
    data = open(os.path.join(os.path.dirname(os.path.abspath(content_file)), path), 'rb').read()
    w, h = struct.unpack('>II', data[16:24])  # PNG IHDR
    cx = int(width_in * EMU); cy = int(cx * h / w)
    rid = f'rIdFig{n}'
    images.append((f'word/media/figure{n}.png', data, rid))
    return ('<w:p><w:pPr><w:keepNext/><w:spacing w:before="120"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{100 + n}" name="Figure {n}"/><wp:cNvGraphicFramePr>'
            '<a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/>'
            '</wp:cNvGraphicFramePr><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="{100 + n}" name="figure{n}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r></w:p>')


def caption(t):
    """Same format as the template's date line: 12 pt italic, centred."""
    i = '<w:i/><w:sz w:val="24"/>'
    return (f'<w:p><w:pPr><w:spacing w:after="200"/><w:jc w:val="center"/><w:rPr>{TNR}{i}</w:rPr></w:pPr>'
            + run(t, i) + '</w:p>')


parts = [title(c['TITLE']), date(*c['DATE'])]
for blk in c['BLOCKS']:
    kind, args = blk[0], blk[1:]
    parts.append({'h': heading, 'p': body, 'b': bullet, 'img': image, 'cap': caption}[kind](*args))
files['word/document.xml'] = (doc[:a] + ''.join(parts) + doc[b:]).encode('utf8')

if images:
    rels = files['word/_rels/document.xml.rels'].decode('utf8')
    new = ''.join(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                  f'relationships/image" Target="{name[5:]}"/>' for name, _, rid in images)
    files['word/_rels/document.xml.rels'] = rels.replace('</Relationships>', new + '</Relationships>').encode('utf8')
    ct = files['[Content_Types].xml'].decode('utf8')
    if 'Extension="png"' not in ct:
        ct = ct.replace('<Default ', '<Default Extension="png" ContentType="image/png"/><Default ', 1)
        files['[Content_Types].xml'] = ct.encode('utf8')
    for name, data, _ in images:
        files[name] = data

hdr = files['word/header1.xml'].decode('utf8')
runs = list(re.finditer(r'<w:r[ >].*?</w:r>', hdr, re.S))
texts = [r for r in runs if '<w:t' in r.group(0)]
first = texts[0].group(0)
new_first = re.sub(r'<w:t[^>]*>[^<]*</w:t>', f'<w:t xml:space="preserve">{escape(c["HEADER"])}</w:t>', first)
for r in reversed(texts[1:]):
    hdr = hdr[:r.start()] + hdr[r.end():]
hdr = hdr.replace(first, new_first, 1)
files['word/header1.xml'] = hdr.encode('utf8')

core = files['docProps/core.xml'].decode('utf8')
core = re.sub(r'<dc:title>[^<]*</dc:title>', f'<dc:title>{escape(c["TITLE"])}</dc:title>', core)
files['docProps/core.xml'] = core.encode('utf8')

with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as o:
    for name, data in files.items():
        o.writestr(name, data)
print('wrote', out)
