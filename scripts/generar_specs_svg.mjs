#!/usr/bin/env node
/**
 * Genera la versión paralela de la documentación SDD con diagramas SVG
 * en `docs/specs-svg/` a partir de la fuente de verdad en `docs/specs/`.
 *
 * Uso:
 *   node scripts/generar_specs_svg.mjs
 *
 * No modifica ningún archivo dentro de `docs/specs/`.
 */

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");

const SRC_DIR = path.join(REPO_ROOT, "docs", "specs");
const DST_DIR = path.join(REPO_ROOT, "docs", "specs-svg");
const DIAGRAMS_DIR = path.join(DST_DIR, "diagramas");

const MERMAID_BLOCK_RE = /```mermaid\r?\n([\s\S]*?)\r?\n```/g;

/**
 * Mapa de nombres semánticos y textos alternativos por documento fuente.
 * Si un documento contiene más bloques que los listados aquí, se aplica
 * automáticamente un sufijo secuencial claro sin fallar.
 */
const SEMANTIC_MAP = {
  "01-modelo-dominio.md": [
    { file: "01-modelo-dominio.svg", alt: "Diagrama de Clases Conceptuales — ElectroStore" },
  ],
  "02-casos-de-uso.md": [
    { file: "02-casos-de-uso.svg", alt: "Diagrama de Casos de Uso — ElectroStore" },
  ],
  "04-estados-y-reglas.md": [
    { file: "04a-estado-comercial.svg", alt: "Ciclo de Vida Comercial de la Orden (Orden.estado)" },
    { file: "04b-estado-logistico.svg", alt: "Ciclo Logístico de la Orden (Orden.estado_envio)" },
  ],
  "05-diagramas-secuencia-sistema.md": [
    { file: "05a-dss-checkout.svg", alt: "DSS-01 — Procesar Compra y Checkout" },
    { file: "05b-dss-webhook-pago.svg", alt: "DSS-02 — Procesar Webhook de Pago" },
    { file: "05c-dss-ttl-expiracion.svg", alt: "DSS-03 — Liberación de Órdenes Pendientes Expiradas (TTL 30 min)" },
    { file: "05d-dss-monitoreo-stock.svg", alt: "DSS-03 — Barrido Diario de Stock Bajo (08:00)" },
    { file: "05e-dss-reembolso.svg", alt: "DSS-03 — Reembolso Administrativo" },
    { file: "05f-dss-gestion-ordenes.svg", alt: "DSS-04 — Gestión Administrativa de Órdenes" },
  ],
  "06-arquitectura-y-despliegue.md": [
    { file: "06a-vista-logica.svg", alt: "Vista Lógica — Capas y Componentes de ElectroStore" },
    { file: "06b-vista-procesos.svg", alt: "Vista de Procesos y Concurrencia" },
    { file: "06c-vista-despliegue.svg", alt: "Vista de Despliegue de ElectroStore" },
  ],
  "07-diseno-interacciones-y-grasp.md": [
    { file: "07a-dsd-crear-orden.svg", alt: "DSD-01 — crearOrden (Caja Blanca)" },
    { file: "07b-dsd-webhook-pago.svg", alt: "DSD-02 — procesarWebhookPago (Caja Blanca)" },
    { file: "07c-dsd-reembolso.svg", alt: "DSD-03a — procesarReembolso (Caja Blanca)" },
    { file: "07d-dsd-eliminar-orden.svg", alt: "DSD-03b — eliminarOrden (Caja Blanca)" },
  ],
};

function getDiagramSpec(mdFilename, index, totalBlocks) {
  const mapped = SEMANTIC_MAP[mdFilename];
  if (mapped && mapped[index]) {
    return mapped[index];
  }
  const stem = mdFilename.replace(/\.md$/i, "");
  const suffix = totalBlocks === 1 ? "" : `-${String.fromCharCode(97 + index)}`;
  return {
    file: `${stem}${suffix}.svg`,
    alt: `Diagrama ${index + 1} de ${stem}`,
  };
}

function transformReadme(content) {
  let updated = content.replace(
    /^#\s+Especificaciones Técnicas SDD — ElectroStore/m,
    "# Especificaciones Técnicas SDD (Versión SVG) — ElectroStore"
  );

  // Actualiza el enlace cruzado en Documentación relacionada para apuntar a la fuente Mermaid
  updated = updated.replace(
    /-\s+\[Versión paralela de especificaciones con diagramas SVG\]\(\.\.\/specs-svg\/README\.md\)/,
    "- [Versión fuente de especificaciones con diagramas Mermaid](../specs/README.md)"
  );

  const regenNote =
    "> **Generación automática:** Esta versión paralela con diagramas vectoriales SVG se genera automáticamente a partir de `docs/specs/` ejecutando `node scripts/generar_specs_svg.mjs`. No edites estos archivos manualmente; realiza los cambios en `docs/specs/` y vuelve a ejecutar el script.\n\n";

  // Inserta la nota justo antes de la sección "## Índice de Especificaciones"
  if (updated.includes("## Índice de Especificaciones")) {
    updated = updated.replace(
      "## Índice de Especificaciones",
      `${regenNote}## Índice de Especificaciones`
    );
  } else {
    updated = `${updated.trimEnd()}\n\n${regenNote}`;
  }

  return updated;
}

const SEQ_RESERVED_ALIASES = new Set([
  "and",
  "end",
  "opt",
  "alt",
  "else",
  "loop",
  "par",
  "rect",
  "critical",
  "option",
  "break",
  "box",
  "note",
]);

function sanitizeMermaidForCli(mmdSource, svgFilename, warnings) {
  const trimmed = mmdSource.trim();
  if (!trimmed.startsWith("sequenceDiagram")) {
    return trimmed;
  }

  let sanitized = trimmed;
  const aliasRe = /^\s*(?:participant|actor)\s+([A-Za-z0-9_]+)\s+as\s+/gm;
  for (const match of trimmed.matchAll(aliasRe)) {
    const alias = match[1];
    if (SEQ_RESERVED_ALIASES.has(alias.toLowerCase())) {
      const safeAlias = `${alias}_ACTOR`;
      const wordRe = new RegExp(`\\b${alias}\\b`, "g");
      sanitized = sanitized.replace(wordRe, safeAlias);
      warnings.push(
        `${svgFilename}: alias reservado '${alias}' en sequenceDiagram normalizado temporalmente a '${safeAlias}' al compilar (docs/specs/ no fue modificado).`
      );
    }
  }
  // En sequenceDiagram, ';' dentro de una línea Note actúa como fin de sentencia en Mermaid
  const lines = sanitized.split(/\r?\n/);
  let noteSemicolonsFixed = 0;
  const fixedLines = lines.map((line) => {
    if (/^\s*Note\b/i.test(line) && line.includes(";")) {
      noteSemicolonsFixed += 1;
      return line.replace(/;/g, " |");
    }
    return line;
  });
  if (noteSemicolonsFixed > 0) {
    sanitized = fixedLines.join("\n");
    warnings.push(
      `${svgFilename}: ';' en ${noteSemicolonsFixed} línea(s) Note reemplazado temporalmente por ' |' al compilar (docs/specs/ no fue modificado).`
    );
  }

  return sanitized;
}

function compileMermaidToSvg(
  mmdSource,
  outputSvgPath,
  tmpDir,
  mermaidCfgPath,
  puppeteerCfgPath,
  warnings
) {
  const baseName = path.basename(outputSvgPath, ".svg");
  const svgFilename = path.basename(outputSvgPath);
  const inputMmdPath = path.join(tmpDir, `${baseName}.mmd`);
  const prepared = sanitizeMermaidForCli(mmdSource, svgFilename, warnings);
  fs.writeFileSync(inputMmdPath, prepared + "\n", "utf-8");

  const args = [
    "-y",
    "@mermaid-js/mermaid-cli",
    "-i",
    inputMmdPath,
    "-o",
    outputSvgPath,
    "-b",
    "white",
    "-c",
    mermaidCfgPath,
    "-p",
    puppeteerCfgPath,
  ];

  const result = execFileSync("npx", args, {
    cwd: REPO_ROOT,
    encoding: "utf-8",
    stdio: ["ignore", "pipe", "pipe"],
  });

  return result;
}

function main() {
  if (!fs.existsSync(SRC_DIR)) {
    console.error(`Error: no se encontró el directorio fuente ${SRC_DIR}`);
    process.exit(1);
  }

  fs.mkdirSync(DIAGRAMS_DIR, { recursive: true });

  // Limpia SVGs previos en docs/specs-svg/diagramas/ para evitar residuos obsoletos
  for (const existing of fs.readdirSync(DIAGRAMS_DIR)) {
    if (existing.endsWith(".svg")) {
      fs.unlinkSync(path.join(DIAGRAMS_DIR, existing));
    }
  }

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "electrostore-mmdc-"));
  const mermaidCfgPath = path.join(tmpDir, "mermaid-config.json");
  const puppeteerCfgPath = path.join(tmpDir, "puppeteer-config.json");

  fs.writeFileSync(
    mermaidCfgPath,
    JSON.stringify(
      {
        theme: "default",
        htmlLabels: false,
        flowchart: { htmlLabels: false },
        class: { htmlLabels: false },
        state: { htmlLabels: false },
        securityLevel: "loose",
      },
      null,
      2
    ),
    "utf-8"
  );

  fs.writeFileSync(
    puppeteerCfgPath,
    JSON.stringify(
      {
        args: ["--no-sandbox", "--disable-setuid-sandbox"],
      },
      null,
      2
    ),
    "utf-8"
  );

  const generatedSvgs = [];
  const warnings = [];

  try {
    const mdFiles = fs
      .readdirSync(SRC_DIR)
      .filter((f) => f.endsWith(".md"))
      .sort();

    for (const mdFile of mdFiles) {
      const srcPath = path.join(SRC_DIR, mdFile);
      const dstPath = path.join(DST_DIR, mdFile);
      const original = fs.readFileSync(srcPath, "utf-8");

      if (mdFile === "README.md") {
        fs.writeFileSync(dstPath, transformReadme(original), "utf-8");
        console.log(`Copiado y actualizado: docs/specs-svg/${mdFile}`);
        continue;
      }

      const matches = [...original.matchAll(MERMAID_BLOCK_RE)];
      if (matches.length === 0) {
        fs.writeFileSync(dstPath, original, "utf-8");
        console.log(`Copiado (sin diagramas): docs/specs-svg/${mdFile}`);
        continue;
      }

      let blockIdx = 0;
      const replaced = original.replace(MERMAID_BLOCK_RE, (_full, mmdBody) => {
        const spec = getDiagramSpec(mdFile, blockIdx, matches.length);
        const svgOutPath = path.join(DIAGRAMS_DIR, spec.file);

        console.log(`Compilando ${mdFile} [bloque ${blockIdx + 1}/${matches.length}] -> diagramas/${spec.file}`);
        try {
          const out = compileMermaidToSvg(
            mmdBody,
            svgOutPath,
            tmpDir,
            mermaidCfgPath,
            puppeteerCfgPath,
            warnings
          );
          if (out && out.trim()) {
            const trimmed = out.trim();
            if (/warn|error|deprecated/i.test(trimmed)) {
              warnings.push(`${spec.file}: ${trimmed}`);
            }
          }
        } catch (err) {
          const stderr = err.stderr ? String(err.stderr).trim() : "";
          const stdout = err.stdout ? String(err.stdout).trim() : "";
          console.error(`Fallo compilando ${spec.file}:`, stderr || stdout || err.message);
          throw err;
        }

        const sizeBytes = fs.statSync(svgOutPath).size;
        generatedSvgs.push({ file: spec.file, bytes: sizeBytes });
        blockIdx += 1;
        return `![${spec.alt}](./diagramas/${spec.file})`;
      });

      fs.writeFileSync(dstPath, replaced, "utf-8");
      console.log(`Generado: docs/specs-svg/${mdFile} (${blockIdx} SVG)`);
    }

    console.log(`\nResumen: ${generatedSvgs.length} diagramas SVG generados en docs/specs-svg/diagramas/`);
    for (const item of generatedSvgs) {
      console.log(`  - ${item.file} (${(item.bytes / 1024).toFixed(1)} KB)`);
    }

    if (warnings.length > 0) {
      console.log("\nAdvertencias capturadas durante el renderizado:");
      for (const w of warnings) {
        console.log(`  ! ${w}`);
      }
    }
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

main();
