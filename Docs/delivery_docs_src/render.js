// Render a document model to .docx (docx-js) and to .html (printed to PDF by Chrome).
// Blocks: {h1}, {h2}, {p}, {bullets:[...]}, {steps:[...]}, {table:{widths, head, rows}},
//         {note:{kind:'warn'|'info', title, text}}, {code:[lines]}, {img:{file, w, h, caption}}
// Inline text: a string, or an array of runs {t, b, i, code}.
const fs = require('fs');
const path = require('path');
const d = require('docx');

const FONT = 'Arial';
const PAGE_W = 12240, MARGIN = 1080, BODY_W = PAGE_W - 2 * MARGIN; // US Letter, 0.75 in margins
const COLORS = { warn: 'FDECEA', warnBar: 'C0392B', info: 'EAF2FB', infoBar: '2A6EBB', head: 'DCE6F0', code: 'F3F3F3' };

const runsOf = (x) => (typeof x === 'string' ? [{ t: x }] : x.map((r) => (typeof r === 'string' ? { t: r } : r)));

function docxRuns(x, extra = {}) {
  return runsOf(x).map((r) => new d.TextRun({
    text: r.t, bold: r.b || extra.bold, italics: r.i,
    font: r.code ? 'Consolas' : FONT, size: r.code ? 19 : (extra.size || 21),
    color: extra.color,
  }));
}

function cell(content, width, opts = {}) {
  return new d.TableCell({
    width: { size: width, type: d.WidthType.DXA },
    shading: opts.fill ? { type: d.ShadingType.CLEAR, color: 'auto', fill: opts.fill } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    borders: opts.borders,
    children: (Array.isArray(content) && content.length && content[0] instanceof d.Paragraph)
      ? content : [new d.Paragraph({ children: docxRuns(content, { bold: opts.bold, size: 19 }) })],
  });
}

function toDocx(model, outFile, dir) {
  const children = [];
  children.push(new d.Paragraph({ style: 'Title', children: [new d.TextRun({ text: model.title, font: FONT })] }));
  children.push(new d.Paragraph({ spacing: { after: 240 }, border: { bottom: { style: d.BorderStyle.SINGLE, size: 6, color: '2A6EBB', space: 4 } },
    children: docxRuns(model.subtitle, { color: '555555' }) }));
  let stepList = 0;
  for (const b of model.blocks) {
    if (b.h1) children.push(new d.Paragraph({ heading: d.HeadingLevel.HEADING_1, children: [new d.TextRun({ text: b.h1, font: FONT })] }));
    else if (b.h2) children.push(new d.Paragraph({ heading: d.HeadingLevel.HEADING_2, children: [new d.TextRun({ text: b.h2, font: FONT })] }));
    else if (b.p) children.push(new d.Paragraph({ spacing: { after: 120 }, children: docxRuns(b.p) }));
    else if (b.bullets) b.bullets.forEach((x) => children.push(new d.Paragraph({ numbering: { reference: 'bul', level: 0 }, spacing: { after: 60 }, children: docxRuns(x) })));
    else if (b.steps) { stepList++; b.steps.forEach((x) => children.push(new d.Paragraph({ numbering: { reference: 'num', level: 0, instance: stepList }, spacing: { after: 60 }, children: docxRuns(x) }))); }
    else if (b.code) {
      b.code.forEach((line, i) => children.push(new d.Paragraph({
        shading: { type: d.ShadingType.CLEAR, color: 'auto', fill: COLORS.code },
        spacing: { before: i === 0 ? 60 : 0, after: i === b.code.length - 1 ? 140 : 0 }, indent: { left: 200 },
        children: [new d.TextRun({ text: line || ' ', font: 'Consolas', size: 19 })] })));
    } else if (b.note) {
      const fill = COLORS[b.note.kind], bar = COLORS[b.note.kind + 'Bar'];
      const none = { style: d.BorderStyle.NONE, size: 0, color: 'FFFFFF' };
      children.push(new d.Table({ width: { size: BODY_W, type: d.WidthType.DXA }, columnWidths: [BODY_W],
        rows: [new d.TableRow({ children: [cell([
          new d.Paragraph({ spacing: { after: 40 }, children: [new d.TextRun({ text: b.note.title, bold: true, font: FONT, size: 21, color: bar })] }),
          ...[].concat(b.note.text).map((t) => new d.Paragraph({ spacing: { after: 40 }, children: docxRuns(t, { size: 20 }) })),
        ], BODY_W, { fill, borders: { top: none, bottom: none, right: none, left: { style: d.BorderStyle.SINGLE, size: 24, color: bar } } })] })] }));
      children.push(new d.Paragraph({ spacing: { after: 60 }, children: [] }));
    } else if (b.table) {
      const t = b.table, tw = t.widths.reduce((a, c) => a + c, 0);
      const rows = [new d.TableRow({ tableHeader: true, children: t.head.map((h, i) => cell(h, t.widths[i], { fill: COLORS.head, bold: true })) })];
      t.rows.forEach((r) => rows.push(new d.TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, t.widths[i])) })));
      children.push(new d.Table({ width: { size: tw, type: d.WidthType.DXA }, columnWidths: t.widths, rows }));
      children.push(new d.Paragraph({ spacing: { after: 100 }, children: [] }));
    } else if (b.img) {
      children.push(new d.Paragraph({ alignment: d.AlignmentType.CENTER, keepNext: true, children: [new d.ImageRun({
        type: 'png', data: fs.readFileSync(path.join(dir, b.img.file)), transformation: { width: b.img.w, height: b.img.h } })] }));
      children.push(new d.Paragraph({ alignment: d.AlignmentType.CENTER, spacing: { after: 160 }, children: docxRuns(b.img.caption, { size: 18, color: '555555' }) }));
    } else if (b.pagebreak) children.push(new d.Paragraph({ children: [new d.PageBreak()] }));
  }
  const H = (size, before, after, color) => ({ run: { font: FONT, size, bold: true, color }, paragraph: { spacing: { before, after }, keepNext: true } });
  const doc = new d.Document({
    creator: 'Umbra project', title: model.title,
    styles: {
      default: { document: { run: { font: FONT, size: 21 } },
        title: H(40, 0, 80, '1F3B5C'), heading1: H(30, 320, 120, '1F3B5C'), heading2: H(24, 220, 80, '2A6EBB') },
    },
    numbering: { config: [
      { reference: 'bul', levels: [{ level: 0, format: d.LevelFormat.BULLET, text: '•', alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
      { reference: 'num', levels: [{ level: 0, format: d.LevelFormat.DECIMAL, text: '%1.', alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] },
    ] },
    sections: [{
      properties: { page: { size: { width: PAGE_W, height: 15840 }, margin: { top: MARGIN, bottom: MARGIN, left: MARGIN, right: MARGIN } } },
      footers: { default: new d.Footer({ children: [new d.Paragraph({ alignment: d.AlignmentType.RIGHT, children: [
        new d.TextRun({ text: model.footer + '   Page ', font: FONT, size: 16, color: '777777' }),
        new d.TextRun({ children: [d.PageNumber.CURRENT], font: FONT, size: 16, color: '777777' })] })] }) },
      children,
    }],
  });
  return d.Packer.toBuffer(doc).then((buf) => fs.writeFileSync(outFile, buf));
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const htmlRuns = (x) => runsOf(x).map((r) => {
  let s = esc(r.t);
  if (r.code) s = `<code>${s}</code>`;
  if (r.b) s = `<b>${s}</b>`;
  if (r.i) s = `<i>${s}</i>`;
  return s;
}).join('');

function toHtml(model, outFile, dir) {
  const o = [];
  o.push(`<h1 class="title">${esc(model.title)}</h1><p class="sub">${htmlRuns(model.subtitle)}</p>`);
  for (const b of model.blocks) {
    if (b.h1) o.push(`<h2>${esc(b.h1)}</h2>`);
    else if (b.h2) o.push(`<h3>${esc(b.h2)}</h3>`);
    else if (b.p) o.push(`<p>${htmlRuns(b.p)}</p>`);
    else if (b.bullets) o.push(`<ul>${b.bullets.map((x) => `<li>${htmlRuns(x)}</li>`).join('')}</ul>`);
    else if (b.steps) o.push(`<ol>${b.steps.map((x) => `<li>${htmlRuns(x)}</li>`).join('')}</ol>`);
    else if (b.code) o.push(`<pre>${b.code.map(esc).join('\n')}</pre>`);
    else if (b.note) o.push(`<div class="note ${b.note.kind}"><div class="nt">${esc(b.note.title)}</div>${[].concat(b.note.text).map((t) => `<p>${htmlRuns(t)}</p>`).join('')}</div>`);
    else if (b.table) {
      const tw = b.table.widths.reduce((a, c) => a + c, 0);
      o.push(`<table><colgroup>${b.table.widths.map((w) => `<col style="width:${(100 * w / tw).toFixed(1)}%">`).join('')}</colgroup><thead><tr>${b.table.head.map((h) => `<th>${htmlRuns(h)}</th>`).join('')}</tr></thead><tbody>${b.table.rows.map((r) => `<tr>${r.map((c) => `<td>${htmlRuns(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`);
    } else if (b.img) {
      const data = fs.readFileSync(path.join(dir, b.img.file)).toString('base64');
      o.push(`<figure><img src="data:image/png;base64,${data}" style="width:${b.img.w}px"><figcaption>${htmlRuns(b.img.caption)}</figcaption></figure>`);
    } else if (b.pagebreak) o.push('<div style="break-after:page"></div>');
  }
  const css = `@page{size:Letter;margin:0.75in 0.75in 0.8in}
body{font:10.5pt Arial,sans-serif;color:#222;line-height:1.4}
.title{font-size:20pt;color:#1F3B5C;margin:0 0 4px}.sub{color:#555;border-bottom:1.5px solid #2A6EBB;padding-bottom:6px;margin-bottom:14px}
h2{font-size:15pt;color:#1F3B5C;margin:18px 0 6px;break-after:avoid}h3{font-size:12pt;color:#2A6EBB;margin:12px 0 4px;break-after:avoid}
p{margin:0 0 6px}ul,ol{margin:0 0 8px;padding-left:26px}li{margin-bottom:3px}
code,pre{font-family:Consolas,monospace;font-size:9.5pt}code{background:#f3f3f3;padding:0 2px}
pre{background:#f3f3f3;padding:6px 10px;margin:4px 0 10px;white-space:pre-wrap;break-inside:avoid}
.note{padding:6px 10px;margin:6px 0 10px;break-inside:avoid}.note p{margin:2px 0}.nt{font-weight:bold}
.warn{background:#FDECEA;border-left:4px solid #C0392B}.warn .nt{color:#C0392B}
.info{background:#EAF2FB;border-left:4px solid #2A6EBB}.info .nt{color:#2A6EBB}
table{border-collapse:collapse;width:100%;margin:4px 0 10px;font-size:9.5pt;table-layout:fixed}
th,td{border:1px solid #bbb;padding:4px 6px;vertical-align:top;text-align:left}th{background:#DCE6F0}tr{break-inside:avoid}
figure{text-align:center;margin:8px 0 12px;break-inside:avoid}figcaption{font-size:9pt;color:#555}img{max-width:100%}`;
  fs.writeFileSync(outFile, `<!DOCTYPE html><html><head><meta charset="utf-8"><title>${esc(model.title)}</title><style>${css}</style></head><body>${o.join('\n')}</body></html>`);
}

module.exports = { toDocx, toHtml };
