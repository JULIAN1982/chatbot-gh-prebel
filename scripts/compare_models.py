"""Paso 4: compara modelos con el banco de preguntas.

Hace cada pregunta de tests/banco_preguntas.json a cada modelo, revisa
las respuestas automáticamente y guarda un informe en data/reportes/.

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.compare_models
    python -m scripts.compare_models --models anthropic/claude-haiku-5.5
    python -m scripts.compare_models --ids salario_minimo,creditos_ambiguo

GASTA CRÉDITO: con 2 modelos y todo el banco, menos de $0,50 USD.
"""

import argparse
import json
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.brain.assistant import Assistant
from app.brain.llm_client import LLMClient
from app.brain.schemas import Channel, Site, StaffType
from app.config import PROJECT_ROOT, get_settings
from app.storage.history import HistoryStore
from scripts.model_eval import evaluate, load_bank

DEFAULT_MODELS = ["anthropic/claude-haiku-5.5", "google/gemma-4-31b-it"]
REPORTS_DIR = PROJECT_ROOT / "data" / "reportes"


def run_model(model: str, questions: list[dict[str, Any]], history_dir: str) -> list[dict[str, Any]]:
    settings = get_settings().model_copy(update={"llm_model": model})
    # Historial temporal (se borra al terminar): solo lo usan las preguntas de
    # seguimiento ("preguntas_previas"). Las demás se hacen sin memoria.
    history = HistoryStore(f"{history_dir}/{model.replace('/', '_')}.db")
    assistant = Assistant(llm=LLMClient(settings), history=history, user_id_salt="banco")
    rows = []
    total = len(questions)
    print(f"\n=== {model} ({total} preguntas) ===")

    for n, q in enumerate(questions, start=1):
        channel = Channel(q.get("canal", "web"))
        staff_type = StaffType(q["tipo_personal"]) if q.get("tipo_personal") else None
        site = Site(q["sede"]) if q.get("sede") else None
        user_id = f"banco:{q['id']}" if q.get("preguntas_previas") else None
        for previous in q.get("preguntas_previas", []):
            assistant.answer(previous, channel, staff_type, site, user_id=user_id)
        reply = assistant.answer(q["pregunta"], channel, staff_type, site, user_id=user_id)
        ev = evaluate(q, reply)
        mark = "✅" if ev.passed else "❌"
        cost = f"${reply.cost_usd:.4f}" if reply.cost_usd is not None else "$ n/d"
        cache = reply.cached_tokens if reply.cached_tokens is not None else "n/d"
        latency = (reply.latency_ms or 0) / 1000
        print(f"  {n:02d}/{total} {mark} {q['id']:<30} {latency:5.1f}s  {cost}  caché={cache}")
        for fail in ev.failures:
            print(f"        ↳ {fail.name}: {fail.detail}")

        rows.append(
            {
                "model": model,
                "question": q,
                "answer": reply.text,
                "classification": reply.classification.model_dump(mode="json"),
                "latency_ms": reply.latency_ms,
                "prompt_tokens": reply.prompt_tokens,
                "completion_tokens": reply.completion_tokens,
                "cached_tokens": reply.cached_tokens,
                "cache_write_tokens": reply.cache_write_tokens,
                "cost_usd": reply.cost_usd,
                "errors": reply.errors,
                "passed": ev.passed,
                "checks": [asdict(c) for c in ev.checks],
            }
        )
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    checks = [c for r in rows for c in r["checks"]]
    latencies = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    prompt = [r["prompt_tokens"] for r in rows if r["prompt_tokens"]]
    cached = [r["cached_tokens"] or 0 for r in rows if r["prompt_tokens"]]
    return {
        "preguntas_ok": sum(r["passed"] for r in rows),
        "preguntas": len(rows),
        "revisiones_ok": sum(c["passed"] for c in checks),
        "revisiones": len(checks),
        "latencia_prom_s": sum(latencies) / len(latencies) / 1000 if latencies else None,
        "latencia_max_s": max(latencies) / 1000 if latencies else None,
        "costo_total_usd": sum(costs) if costs else None,
        "costo_por_100_usd": sum(costs) / len(costs) * 100 if costs else None,
        "tokens_entrada_prom": sum(prompt) / len(prompt) if prompt else None,
        "pct_entrada_desde_cache": sum(cached) / sum(prompt) * 100 if prompt else None,
        "con_errores": sum(bool(r["errors"]) for r in rows),
    }


def _fmt(value: Any, pattern: str) -> str:
    return pattern.format(value) if value is not None else "n/d"


def write_report(results: dict[str, list[dict[str, Any]]], stamp: str) -> tuple[str, str]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    md_path = REPORTS_DIR / f"comparacion_{stamp}.md"
    json_path = REPORTS_DIR / f"comparacion_{stamp}.json"

    lines = [f"# Comparación de modelos — {stamp}", "", "## Resumen", ""]
    lines += [
        "| Modelo | Preguntas OK | Revisiones OK | Latencia prom. / máx. | Costo total | Costo por 100 | Tokens entrada prom. | % entrada desde caché | Con errores |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for model, rows in results.items():
        s = summarize(rows)
        lines.append(
            f"| `{model}` | {s['preguntas_ok']}/{s['preguntas']} | {s['revisiones_ok']}/{s['revisiones']} "
            f"| {_fmt(s['latencia_prom_s'], '{:.1f}')} s / {_fmt(s['latencia_max_s'], '{:.1f}')} s "
            f"| {_fmt(s['costo_total_usd'], '${:.4f}')} | {_fmt(s['costo_por_100_usd'], '${:.2f}')} "
            f"| {_fmt(s['tokens_entrada_prom'], '{:,.0f}')} | {_fmt(s['pct_entrada_desde_cache'], '{:.0f}%')} "
            f"| {s['con_errores']} |"
        )

    lines += ["", "## Detalle por pregunta", ""]
    by_id: dict[str, list[dict[str, Any]]] = {}
    for rows in results.values():
        for r in rows:
            by_id.setdefault(r["question"]["id"], []).append(r)

    for qid, rows in by_id.items():
        q = rows[0]["question"]
        ctx = ", ".join(
            f"{k}={q[k]}" for k in ("canal", "tipo_personal", "sede") if q.get(k)
        ) or "canal=web"
        lines += [f"### {qid}", ""]
        for previous in q.get("preguntas_previas", []):
            lines.append(f"**Pregunta previa:** {previous}  ")
        lines += [f"**Pregunta:** {q['pregunta']}  ", f"**Contexto:** {ctx}"]
        if q.get("revision_manual"):
            lines.append(f"**👀 Revisar a ojo:** {q['revision_manual']}")
        for r in rows:
            mark = "✅" if r["passed"] else "❌"
            c = r["classification"]
            lines += [
                "",
                f"#### {mark} `{r['model']}`",
                "",
                f"`{c['categoria_consulta']}` / `{c['ruta_tomada']}` · tema: {c['tema_especifico']!r} "
                f"· motivo: {c['motivo_o_brecha']!r} · fuente: {c['fuente']!r}",
                "",
            ]
            for fail in (ch for ch in r["checks"] if not ch["passed"]):
                lines.append(f"- ❌ **{fail['name']}**: {fail['detail']}")
            lines += ["", "<details><summary>Respuesta</summary>", "", r["answer"], "", "</details>"]
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(md_path.relative_to(PROJECT_ROOT)), str(json_path.relative_to(PROJECT_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Compara modelos con el banco de preguntas.")
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS, help="Modelos a comparar.")
    parser.add_argument("--ids", default="", help="Solo estas preguntas (IDs separados por coma).")
    args = parser.parse_args()

    try:
        get_settings()
    except ValidationError:
        print("❌ Falta configurar el archivo .env (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL).")
        return 1

    questions = load_bank()
    if args.ids:
        wanted = {i.strip() for i in args.ids.split(",") if i.strip()}
        unknown = wanted - {q["id"] for q in questions}
        if unknown:
            print(f"❌ IDs que no existen en el banco: {sorted(unknown)}")
            return 1
        questions = [q for q in questions if q["id"] in wanted]

    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as history_dir:
        results = {model: run_model(model, questions, history_dir) for model in args.models}

    print("\n=== Resumen ===")
    for model, rows in results.items():
        s = summarize(rows)
        print(
            f"  {model}: {s['preguntas_ok']}/{s['preguntas']} preguntas OK, "
            f"{s['revisiones_ok']}/{s['revisiones']} revisiones OK, "
            f"latencia prom. {_fmt(s['latencia_prom_s'], '{:.1f}')} s, "
            f"costo {_fmt(s['costo_total_usd'], '${:.4f}')} "
            f"(≈ {_fmt(s['costo_por_100_usd'], '${:.2f}')} por 100), "
            f"caché {_fmt(s['pct_entrada_desde_cache'], '{:.0f}%')}"
        )

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    md, js = write_report(results, stamp)
    print(f"\nTiempo total: {(time.perf_counter() - started) / 60:.1f} min")
    print(f"Informe: {md}")
    print(f"Datos:   {js}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
