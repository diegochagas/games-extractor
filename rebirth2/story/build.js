// Saint Seiya Rebirth 2 - story book (pt-BR).  node build.js story_book.json OUT_DIR
// One .docx per volume (story_prep.py decides the volumes); docx-odt-convert turns them into .odt
// with a page-numbered table of contents. Same page design as unity/story/build.js.
const fs = require('fs'), path = require('path');
const { Document, Packer, Paragraph, TextRun, HeadingLevel, ImageRun, PageBreak, Footer, PageNumber, AlignmentType, TableOfContents } = require('docx');
const BOOK = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const OUT_DIR = process.argv[3];
fs.mkdirSync(OUT_DIR, { recursive: true });
const FONT = 'Calibri', CJK_FONT = 'Noto Sans CJK SC';
const SPEAKER_COLOURS = ['1F3864', '833C0B', '375623', '7030A0', '806000', '1F4E79', 'C00000', '3A3A3A'];
const INTRO = 'A história do jogo chinês Saint Seiya Rebirth 2 em português, com todas as falas dos personagens na ordem das cenas do jogo. Os nomes dos personagens e dos golpes ficam no original japonês. O texto original em chinês aparece em cinza abaixo de cada fala.';

const run = (text, options = {}) => new TextRun({ text: String(text == null ? '' : text), font: FONT, size: 21, ...options });
const chinese = (text, options = {}) => new TextRun({ text: String(text == null ? '' : text), font: { name: CJK_FONT, eastAsia: CJK_FONT }, size: 15, color: '7F7F7F', ...options });
const paragraph = (children, options = {}) => new Paragraph({ spacing: { after: 100 }, ...options, children: Array.isArray(children) ? children : [children] });
const heading = (level, text, options = {}) => new Paragraph({ heading: level, keepNext: true, ...options, children: [new TextRun({ text, font: FONT })] });

/** [width, height] of a PNG file, read from its header. */
function pngSize(file) {
  const bytes = fs.readFileSync(file);
  return bytes.slice(1, 4).toString() === 'PNG' ? [bytes.readUInt32BE(16), bytes.readUInt32BE(20)] : [400, 300];
}

/** A centred picture paragraph scaled to fit maxWidth x maxHeight, or null when the file is missing. */
function picture(file, maxWidth = 520, maxHeight = 300) {
  if (!file || !fs.existsSync(file)) return null;
  const [width, height] = pngSize(file);
  const scale = Math.min(maxWidth / width, maxHeight / height, 1.0);
  const image = new ImageRun({ type: 'png', data: fs.readFileSync(file), transformation: { width: Math.round(width * scale), height: Math.round(height * scale) } });
  return new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 80, after: 80 }, children: [image] });
}

/** The paragraphs of one scene's lines: speaker in a colour of its own, pt-BR, then the Chinese in grey. */
function dialogue(lines) {
  const colours = {};
  const paragraphs = [];
  for (const line of lines) {
    if (!(line.speaker in colours)) colours[line.speaker] = SPEAKER_COLOURS[Object.keys(colours).length % SPEAKER_COLOURS.length];
    paragraphs.push(new Paragraph({ spacing: { after: 10 }, indent: { left: 360, hanging: 360 }, keepNext: true, children: [run(line.speaker + ': ', { bold: true, color: colours[line.speaker], size: 20 }), run(line.pt, { size: 20 })] }));
    paragraphs.push(new Paragraph({ spacing: { after: 90 }, indent: { left: 360 }, children: [chinese(line.zh)] }));
  }
  return paragraphs;
}

function coverPage(volume) {
  const list = BOOK.volumes.map(v => paragraph(run(`${v.num} - ${v.title}`, { size: 17, bold: v.num === volume.num, color: v.num === volume.num ? '1F3864' : '595959' }), { spacing: { after: 20 } }));
  return [
    paragraph(run(BOOK.title, { size: 44, bold: true }), { spacing: { before: 1200, after: 100 } }),
    paragraph(chinese(BOOK.title_zh, { size: 26, color: '595959' }), { spacing: { after: 60 } }),
    paragraph(run(`Volume ${volume.num}: ${volume.title}`, { size: 30, color: '1F3864', bold: true }), { spacing: { after: 200 } }),
    paragraph(run(INTRO, { size: 19 }), { spacing: { after: 200 } }),
    ...list,
    new Paragraph({ children: [new PageBreak()] }),
    paragraph(run('Sumário', { size: 34, bold: true, color: '1F3864' }), { spacing: { after: 200 } }),
    new TableOfContents('Sumário', { hyperlink: true, headingStyleRange: '1-2' }),
  ];
}

function chapterPages(chapter) {
  const pages = [heading(HeadingLevel.HEADING_1, chapter.name, { pageBreakBefore: true })];
  if (chapter.name_zh) pages.push(paragraph(chinese(chapter.name_zh, { size: 18 }), { spacing: { after: 120 } }));
  for (const scene of chapter.scenes) {
    pages.push(heading(HeadingLevel.HEADING_2, scene.title || `Cena ${scene.id}`));
    if (scene.title_zh) pages.push(paragraph(chinese(scene.title_zh)));
    const image = picture(scene.picture);
    if (image) pages.push(image);
    pages.push(...dialogue(scene.lines));
  }
  return pages;
}

function volumeDocument(volume) {
  const style = (id, name, size, color) => ({ id, name, basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { size, bold: true, color, font: FONT }, paragraph: { spacing: { before: 240, after: 110 } } });
  const footer = new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [run(`${BOOK.title} - Volume ${volume.num}   `, { size: 15, color: '7F7F7F' }), new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 15, color: '7F7F7F' })] })] });
  return new Document({
    styles: { default: { document: { run: { font: FONT, size: 21 } } }, paragraphStyles: [style('Heading1', 'Heading 1', 32, '1F3864'), style('Heading2', 'Heading 2', 24, '2E75B6')] },
    features: { updateFields: true },
    sections: [{ properties: { page: { margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } }, footers: { default: footer }, children: [...coverPage(volume), ...volume.chapters.flatMap(chapterPages)] }],
  });
}

(async () => {
  for (const volume of BOOK.volumes) {
    const name = `${BOOK.title} - Volume ${volume.num} - ${volume.title.replace(/[\\/:*?"<>|\n\r\t]+/g, ' ').replace(/\s+/g, ' ').slice(0, 80).trim()}.docx`;
    fs.writeFileSync(path.join(OUT_DIR, name), await Packer.toBuffer(volumeDocument(volume)));
    console.log('wrote', name);
  }
})();
