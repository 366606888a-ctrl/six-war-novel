// 离线版与 word.py 使用相同的分段、封面和分页规则。只读取内嵌模板。
(() => {
  "use strict";
  const utf8 = new TextEncoder();
  const mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

  function documentXml(chapters) {
    if (!chapters.length) throw new Error("没有找到正文。");
    const rows = chapters.map((chapter, index) => {
      if (/[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]/u.test(chapter)) {
        throw new Error(`第 ${index + 1} 个文件含有 Word 无法保存的控制字符。`);
      }
      const [heading, ...lines] = chapter.replace(/^\ufeff/, "").split(/\r\n|[\r\n\x85\u2028\u2029]/);
      if (!heading.startsWith("# ") || !heading.slice(2).trim()) {
        throw new Error(`第 ${index + 1} 个文件首行须以“# ”开头，后接回目。`);
      }
      return { title: heading.slice(2), lines };
    });

    const body = [];
    function add(style, text = "", newPage = false) {
      const escaped = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      const page = newPage ? "<w:pageBreakBefore/>" : "";
      const run = text ? `<w:r><w:t xml:space="preserve">${escaped}</w:t></w:r>` : "";
      body.push(`<w:p><w:pPr><w:pStyle w:val="${style}"/>${page}</w:pPr>${run}</w:p>`);
    }
    add("CoverTitle", "六 国 志");
    add("CoverSubtitle", "工作稿 · 微信阅读版");
    add("CoverRule");
    const separate = rows.length > 5 || rows.reduce((n, row) => n + [...row.title].length, 0) > 60;
    if (separate) add("CoverMeta", `共 ${rows.length} 回`);
    rows.forEach(({ title }, i) => add("CoverTocItem", title, separate && i === 0));
    if (!separate) add("CoverMeta", `共 ${rows.length} 回 · 手机阅读`);
    for (const { title, lines } of rows) {
      add("Heading1", title);
      for (const line of lines) {
        if (line.trim()) add(line.replace(/\s/g, "") === "◆◆◆" ? "SceneBreak" : "Normal", line);
      }
    }
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <w:body>
    ${body.join("\n    ")}
    <w:sectPr>
      <w:footerReference w:type="default" r:id="rId3"/>
      <w:pgSz w:w="8391" w:h="11906"/>
      <w:pgMar w:top="907" w:right="794" w:bottom="907" w:left="794" w:header="454" w:footer="454" w:gutter="0"/>
      <w:titlePg/>
    </w:sectPr>
  </w:body>
</w:document>`;
  }

  function metadataXml(now) {
    return `<?xml version="1.0" encoding="UTF-8"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
  xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>六国志（微信阅读版）</dc:title>
  <dc:subject>工作稿</dc:subject>
  <dc:description>A5 大字阅读版</dc:description>
  <dcterms:created xsi:type="dcterms:W3CDTF">${now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">${now}</dcterms:modified>
</cp:coreProperties>`;
  }

  // DOCX 是 ZIP 容器。使用 STORE 模式，无需联网下载压缩库。
  const crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
    for (let i = 0; i < 8; i++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
    return value;
  });

  function pack(files) {
    const content = [], directory = [];
    let offset = 0, directorySize = 0;
    for (const [path, data] of files) {
      const name = utf8.encode(path);
      let crc = 0xffffffff;
      for (const byte of data) crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 255];

      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x0800, true); // UTF-8
      local.setUint16(12, 33, true); // ZIP 日期起点 1980-01-01
      local.setUint32(14, ~crc, true);
      local.setUint32(18, data.length, true);
      local.setUint32(22, data.length, true);
      local.setUint16(26, name.length, true);
      content.push(local, name, data);

      const entry = new DataView(new ArrayBuffer(46));
      entry.setUint32(0, 0x02014b50, true);
      entry.setUint16(4, 20, true);
      new Uint8Array(entry.buffer).set(new Uint8Array(local.buffer, 4), 6);
      entry.setUint32(42, offset, true);
      directory.push(entry, name);
      offset += local.byteLength + name.length + data.length;
      directorySize += entry.byteLength + name.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, files.size, true);
    end.setUint16(10, files.size, true);
    end.setUint32(12, directorySize, true);
    end.setUint32(16, offset, true);
    return new Blob([...content, ...directory, end], { type: mime });
  }

  window.wordFromChapters = function (chapters) {
    const xml = documentXml(chapters);
    if (!window.wordParts?.["[Content_Types].xml"]) throw new Error("缺少 Word 排版模板。");
    const files = new Map();
    for (const [path, base64] of Object.entries(window.wordParts)) {
      files.set(path, Uint8Array.from(atob(base64), char => char.charCodeAt(0)));
    }
    files.set("word/document.xml", utf8.encode(xml));
    files.set("docProps/core.xml", utf8.encode(metadataXml(new Date().toISOString().slice(0, 19) + "Z")));
    return pack(files);
  };
})();
