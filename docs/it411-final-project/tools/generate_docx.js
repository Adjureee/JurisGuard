// Build the editable Word version of the IT411 document from blocks.json.
// Usage: node generate_docx.js <blocks.json> <figures-dir> <screenshots-dir> <out.docx>
// Needs the "docx" npm package (npm install docx).
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, Footer, PageNumber,
  TableOfContents, HeadingLevel, WidthType, ShadingType, PageOrientation, BorderStyle, AlignmentType,
  LevelFormat, VerticalAlign,
} = require("docx");

const [blocksPath, figDir, shotDir, outPath] = process.argv.slice(2);
const data = JSON.parse(fs.readFileSync(blocksPath, "utf8"));

const FONT = "Arial";
const PORTRAIT_W = 11906 - 2 * 1440;   // A4 portrait content width (DXA)
const LANDSCAPE_W = 16838 - 2 * 1440;  // A4 landscape content width (DXA)
const BORDER = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
const BORDERS = { top: BORDER, bottom: BORDER, left: BORDER, right: BORDER };
const NO_BORDER = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const NO_BORDERS = { top: NO_BORDER, bottom: NO_BORDER, left: NO_BORDER, right: NO_BORDER };

function runs(list, size, extra = {}) {
  const out = [];
  for (const r of list) {
    if (r.br) { out.push(new TextRun({ break: 1 })); continue; }
    out.push(new TextRun({
      text: r.text, size, bold: r.bold || extra.bold, font: r.code ? "Consolas" : FONT,
      highlight: r.fill ? "yellow" : undefined, color: extra.color,
    }));
  }
  return out;
}

function pngSize(file) {
  const b = fs.readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), data: b };
}

function imageParagraph(file, alt, maxWidthPx) {
  const { w, h, data: bytes } = pngSize(file);
  const width = Math.min(maxWidthPx, w), height = Math.round(width * h / w);
  return new Paragraph({
    alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
    children: [new ImageRun({ type: "png", data: bytes, transformation: { width, height },
      altText: { title: alt.slice(0, 80) || "figure", description: alt || "figure", name: path.basename(file) } })],
  });
}

function columnWidths(rows, declared, total) {
  const n = rows[0].length;
  let weights;
  if (declared && declared.length === n) {
    weights = declared;
  } else {
    weights = Array.from({ length: n }, (_, c) => {
      const lens = rows.map((r) => (r[c] ? r[c].runs.map((x) => x.text || "").join("").length : 0));
      const avg = lens.reduce((a, b) => a + b, 0) / lens.length;
      return Math.min(50, Math.max(6, avg));
    });
  }
  const sum = weights.reduce((a, b) => a + b, 0);
  const min = Math.floor(total * 0.045);
  let widths = weights.map((w) => Math.max(min, Math.round((w / sum) * total)));
  const diff = total - widths.reduce((a, b) => a + b, 0);
  widths[widths.indexOf(Math.max(...widths))] += diff;
  return widths;
}

function buildTable(block, totalWidth) {
  const size = block.log ? 14 : 19;
  const rows = block.rows.filter((r) => r.length);
  const widths = columnWidths(rows, block.widths, totalWidth);
  const out = [];
  if (block.caption) {
    out.push(new Paragraph({ keepNext: true, spacing: { before: 120, after: 60, line: 240 },
      children: [new TextRun({ text: block.caption, bold: true, size: 20, font: FONT })] }));
  }
  const trs = rows.map((cells, ri) => new TableRow({
    tableHeader: ri === 0 && cells.every((c) => c.header),
    cantSplit: true,
    children: cells.map((cell, ci) => new TableCell({
      width: { size: widths[ci], type: WidthType.DXA },
      borders: block.signoff ? NO_BORDERS : BORDERS,
      shading: cell.header ? { fill: "E6E6E6", type: ShadingType.CLEAR, color: "auto" } : undefined,
      margins: { top: 40, bottom: 40, left: 70, right: 70 },
      verticalAlign: VerticalAlign.TOP,
      children: [new Paragraph({
        alignment: block.signoff ? AlignmentType.CENTER : AlignmentType.LEFT,
        spacing: { line: 240, before: 0, after: 0 },
        children: runs(cell.runs, size, { bold: cell.header }),
      })],
    })),
  }));
  out.push(new Table({ width: { size: totalWidth, type: WidthType.DXA }, columnWidths: widths, rows: trs }));
  out.push(new Paragraph({ spacing: { before: 0, after: 120 }, children: [] }));
  return out;
}

function buildBlocks(blocks, totalWidth, ctx, firstPageBreak) {
  const out = [];
  let first = true;
  for (const b of blocks) {
    const pb = firstPageBreak && first;
    if (b.type === "heading") {
      if (ctx.kind === "part" && b.level === 1 && b.runs.map((r) => r.text).join("") === "Table of Contents") {
        out.push(new Paragraph({ pageBreakBefore: pb, spacing: { after: 160 }, children: [new TextRun({ text: "TABLE OF CONTENTS", bold: true, size: 32, font: FONT })] }));
        out.push(new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-2" }));
        first = false;
        continue;
      }
      if (ctx.kind === "title") {
        out.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 120 },
          children: [new TextRun({ text: b.runs.map((r) => r.text).join(""), bold: true, size: 56, font: FONT })] }));
      } else {
        out.push(new Paragraph({
          heading: [HeadingLevel.HEADING_1, HeadingLevel.HEADING_2, HeadingLevel.HEADING_3][b.level - 1],
          pageBreakBefore: pb && b.level === 1,
          children: runs(b.runs, undefined),
        }));
      }
    } else if (b.type === "p") {
      const note = b.cls.includes("note");
      const sub = b.cls.includes("sub");
      out.push(new Paragraph({
        pageBreakBefore: pb,
        alignment: ctx.kind === "title" ? AlignmentType.CENTER : AlignmentType.LEFT,
        spacing: { line: note ? 276 : 360, before: 0, after: sub ? 480 : 140 },
        children: runs(b.runs, note ? 20 : sub ? 28 : 24),
      }));
    } else if (b.type === "list") {
      for (const item of b.items) {
        out.push(new Paragraph({
          numbering: { reference: b.ref, level: 0 }, spacing: { line: 360, after: 60 },
          children: runs(item, 24),
        }));
      }
    } else if (b.type === "table") {
      if (ctx.kind === "title") {
        // title page "members / section / instructor" table: borderless two columns
        b.signoff = true;
      }
      out.push(...buildTable(b, totalWidth));
    } else if (b.type === "image") {
      const file = b.svg_index !== undefined
        ? path.join(figDir, `fig_${b.svg_index}.png`)
        : path.join(shotDir, path.basename(b.src));
      const alt = b.alt || (b.caption || []).map((r) => r.text || "").join("");
      out.push(imageParagraph(file, alt, 600));
      if (b.caption && b.caption.length) {
        out.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { line: 260, after: 200 },
          children: runs(b.caption, 20) }));
      }
    }
    first = false;
  }
  return out;
}

// numbering: one bullet list plus one numbered list per <ol>
const numberingConfig = [{
  reference: "bullets",
  levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 540, hanging: 270 } } } }],
}];
const olRefs = new Set();
for (const s of data.sections) for (const b of s.blocks) if (b.type === "list" && b.ordered) olRefs.add(b.ref);
for (const ref of olRefs) {
  numberingConfig.push({ reference: ref, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.",
    alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] });
}

const footer = new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
  children: [new TextRun({ children: [PageNumber.CURRENT], size: 20, font: FONT })] })] });
const portrait = { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } };
const landscape = { page: { size: { width: 11906, height: 16838, orientation: PageOrientation.LANDSCAPE },
  margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } };

// Group the HTML sections into Word sections: portrait ... landscape log sheet ... portrait.
const groups = [];
for (const s of data.sections) {
  const mode = "portrait"; // one uniform A4 portrait layout
  if (!groups.length || groups[groups.length - 1].mode !== mode) groups.push({ mode, sections: [] });
  groups[groups.length - 1].sections.push(s);
}
const docSections = groups.map((g) => {
  const width = g.mode === "landscape" ? LANDSCAPE_W : PORTRAIT_W;
  const children = [];
  g.sections.forEach((s) => children.push(...buildBlocks(s.blocks, width, { kind: s.kind }, s.kind === "part")));
  return { properties: g.mode === "landscape" ? landscape : portrait, footers: { default: footer }, children };
});

const heading = (size, before, after) => ({
  run: { font: FONT, size, bold: true, color: "000000" },
  paragraph: { spacing: { before, after, line: 300 }, keepNext: true, keepLines: true },
});
const doc = new Document({
  creator: "JurisGuard IT411 group",
  title: "JurisGuard - IT411 Capstone Integration Documentation",
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: 24 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 32, bold: true, allCaps: true, color: "000000" },
        paragraph: { spacing: { before: 0, after: 240, line: 300 }, keepNext: true, keepLines: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: heading(26, 360, 120).run, paragraph: { ...heading(26, 360, 120).paragraph, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: heading(24, 240, 80).run, paragraph: { ...heading(24, 240, 80).paragraph, outlineLevel: 2 } },
    ],
  },
  numbering: { config: numberingConfig },
  sections: docSections,
});

Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync(outPath, buf);
  console.log("wrote", outPath, buf.length, "bytes");
});
