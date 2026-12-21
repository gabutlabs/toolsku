// Keep a single page bitmap. Editing a mark only redraws the overlay.
const preview = document.querySelector("#preview");
const loading = document.querySelector("#loading");
const pager = document.querySelector("#pager");
const notice = document.querySelector("#notice");
const form = document.querySelector("#editor");
const fields = form.elements;
let background, pdfTask, renderTask, logo, textMask;
let sourceVersion = 0;
let pageNumber = 1;
let pageCount = 0;
let frame;

function canvas(width, height) {
    const node = document.createElement("canvas");
    node.width = Math.max(1, Math.round(width));
    node.height = Math.max(1, Math.round(height));
    return node;
}

function textImage(text, color) {
    if (!text) return null;
    if (textMask?.text === text && textMask.color === color) return textMask.image;
    const image = canvas(1, 1);
    const ctx = image.getContext("2d");
    const font = "128px Aileron";
    ctx.font = font;
    const m = ctx.measureText(text);
    image.width = Math.ceil(m.actualBoundingBoxLeft + m.actualBoundingBoxRight);
    image.height = Math.ceil(m.actualBoundingBoxAscent + m.actualBoundingBoxDescent);
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.fillText(text, m.actualBoundingBoxLeft, m.actualBoundingBoxAscent);
    textMask = { text, color, image };
    return image;
}

function drawMark(ctx, image) {
    const { width, height } = ctx.canvas;
    const angle = Number(fields.rotation.value) * Math.PI / 180;
    const c = Math.abs(Math.cos(angle));
    const s = Math.abs(Math.sin(angle));
    const rw = image.width * c + image.height * s;
    const rh = image.width * s + image.height * c;
    const repeat = fields.repeat.checked;
    const side = Math.min(width, height);
    const margin = repeat ? 0 : side * 0.03;
    // Match the rotated bounding box used by watermark_layout.py.
    const scale = Math.min(
        Math.min(width * fields.size.value / 100, width - 2 * margin) / rw,
        (height - 2 * margin) / rh
    );
    const w = rw * scale, h = rh * scale;
    const x = (width - w) / 2, y = (height - h) / 2;
    function stamp(left, top) {
        ctx.save();
        ctx.translate(left + w / 2, top + h / 2);
        ctx.rotate(angle);
        ctx.scale(scale, scale);
        ctx.globalAlpha = Number(fields.opacity.value) / 100;
        ctx.drawImage(image, -image.width / 2, -image.height / 2);
        ctx.restore();
    }
    if (!repeat) {
        const position = fields.position.value;
        stamp(position.endsWith("left") ? margin : position.endsWith("right") ? 2 * x - margin : x,
              position.startsWith("top") ? margin : position.startsWith("bottom") ? 2 * y - margin : y);
        return;
    }
    const dx = w + 0.05 * side, dy = h + 0.05 * side;
    const columns = Math.ceil((x + w) / dx) - 1;
    const rows = Math.ceil((y + h) / dy) - 1;
    for (let row = -rows; row <= rows; row++) {
        for (let col = -columns; col <= columns; col++) stamp(x + col * dx, y + row * dy);
    }
}

export function updatePreview() {
    const pages = fields.pages;
    let selected = true;
    let error = "";
    if (!pages.disabled) {
        selected = false;
        for (const item of pages.value.split(",")) {
            const [start, end = start] = item.split("-").map(Number);
            if (!/^[1-9][0-9]*(?:-[1-9][0-9]*)?$/.test(item) || start > end || (pageCount && end > pageCount)) {
                error = "Enter valid pages in ascending ranges, such as 1,3-5.";
                break;
            }
            if (start <= pageNumber && pageNumber <= end) selected = true;
        }
    }
    pages.setCustomValidity(error);
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
        if (!background) return;
        const ctx = preview.getContext("2d");
        ctx.clearRect(0, 0, preview.width, preview.height);
        ctx.drawImage(background, 0, 0);
        notice.textContent = error || (selected ? "" : "This page will stay unmarked.");
        if (error || !selected) return;
        if (fields.kind.value === "logo" && !logo && fields.logo.files.length) {
            notice.textContent = "Logo preview unavailable. You can still apply the watermark.";
        }
        const mark = fields.kind.value === "text" ? textImage(fields.text.value.trim(), fields.color.value) : logo;
        if (mark?.width && mark.height) drawMark(ctx, mark);
    });
}

async function bitmap(file, limit) {
    const url = URL.createObjectURL(file);
    try {
        const image = new Image();
        image.src = url;
        await image.decode();
        const scale = Math.min(1, limit / Math.max(image.naturalWidth, image.naturalHeight));
        const node = canvas(image.naturalWidth * scale, image.naturalHeight * scale);
        node.getContext("2d").drawImage(image, 0, 0, node.width, node.height);
        return node;
    } finally {
        URL.revokeObjectURL(url);
    }
}

export async function loadLogo(file) {
    logo = null;
    updatePreview();
    if (!file) return;
    const image = await bitmap(file, 800).catch(() => null);
    if (file === fields.logo.files[0]) {
        logo = image;
        updatePreview();
    }
}

function resetPreview() {
    renderTask?.cancel();
    renderTask = null;
    background = null;
    preview.hidden = true;
    preview.width = preview.height = 1;
    notice.textContent = "";
    loading.hidden = false;
    loading.textContent = "Preparing preview…";
    return ++sourceVersion;
}

function showPreview(image) {
    background = image;
    preview.width = image.width;
    preview.height = image.height;
    preview.hidden = false;
    loading.hidden = true;
    updatePreview();
}

function unavailable() {
    loading.textContent = "Preview unavailable. You can still apply the watermark on the server.";
}

async function goTo(number) {
    const version = resetPreview();
    pageNumber = number;
    document.querySelector("#counter").textContent = number + " / " + pageCount;
    document.querySelector("#prev").disabled = number === 1;
    document.querySelector("#next").disabled = number === pageCount;
    let page;
    try {
        const pdf = await pdfTask.promise;
        page = await pdf.getPage(number);
        if (version !== sourceVersion) return;
        const { width, height } = page.getViewport({ scale: 1 });
        const viewport = page.getViewport({ scale: 1200 / Math.max(width, height) });
        const node = canvas(viewport.width, viewport.height);
        renderTask = page.render({ canvasContext: node.getContext("2d"), viewport });
        await renderTask.promise;
        if (version === sourceVersion) showPreview(node);
    } catch {
        if (version === sourceVersion) unavailable();
    } finally {
        page?.cleanup();
    }
}

export async function loadSource(file, isPdf) {
    const version = resetPreview();
    pdfTask?.destroy().catch(() => {});
    pdfTask = null;
    pager.hidden = true;
    pageCount = 0;
    pageNumber = 1;
    if (!file) return;
    try {
        if (!isPdf) {
            const image = await bitmap(file, 1200);
            if (version === sourceVersion) showPreview(image);
            return;
        }
        const base = "/assets/pdfjs/";
        const library = await import(base + "pdf.min.mjs");
        if (version !== sourceVersion) return;
        library.GlobalWorkerOptions.workerSrc = base + "pdf.worker.min.mjs";
        library.GlobalWorkerOptions.rendererSrc = base + "pdf.renderer.min.mjs";
        const url = new URL(base, location.href);
        const data = await file.arrayBuffer();
        if (version !== sourceVersion) return;
        pdfTask = library.getDocument({
            data, isEvalSupported: false, maxImageSize: 40000000,
            cMapUrl: url + "cmaps/", standardFontDataUrl: url + "standard_fonts/",
            wasmUrl: url + "wasm/"
        });
        const pdf = await pdfTask.promise;
        if (version !== sourceVersion) return;
        pageCount = pdf.numPages;
        pager.hidden = pageCount < 2;
        await goTo(1);
    } catch {
        if (version === sourceVersion) unavailable();
    }
}

document.querySelector("#prev").onclick = () => goTo(pageNumber - 1);
document.querySelector("#next").onclick = () => goTo(pageNumber + 1);
document.fonts.load("128px Aileron").then(() => {
    textMask = null;
    updatePreview();
});
