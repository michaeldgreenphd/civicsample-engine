"""Part 4: Retrieve PubMed metadata and free PMC full text for 100 main heart failure studies.

Strict public-data and privacy hygiene:
- Public NCBI E-utilities and Europe PMC open-access fullTextXML only (no paid APIs).
- Rate limited to <= 1.8 requests/sec; stops immediately on HTTP 429 or 403.
- Strips author lists, collaborators, affiliations, correspondence, emails, acknowledgments,
  and reference lists in memory BEFORE saving any file to disk.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIALS_PATH = REPO_ROOT / "like_you" / "export" / "v1" / "trials.json"
RAW_STUDIES_PATH = REPO_ROOT / "like_you" / "data" / "raw_studies.jsonl.gz"
CORPUS_PATH = REPO_ROOT / "like_you" / "data" / "papers_sample_100_corpus.jsonl.gz"
SAMPLE_SEED = 20261230
SAMPLE_SIZE = 100
MIN_DELAY_SEC = 1.2
USER_AGENT = "civicsample-engine/1.0 (public clinical trial reporting check)"
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
WS_RE = re.compile(r"\s+")
SUPPLEMENT_RE = re.compile(
    r"\b(?:supplement(?:ary|al)?|online\s+(?:appendix|table|figure|material|data|supplement)|e-?appendix|e-?table|e-?figure|appendix\s+[A-Z0-9])\b",
    re.IGNORECASE,
)

# Tags stripped unconditionally from PMC XML before extracting prose/tables/captions.
_DROP_TAGS = {
    "contrib-group",
    "contrib",
    "aff",
    "aff-alternatives",
    "author-notes",
    "corresp",
    "email",
    "uri",
    "ext-link",
    "ack",
    "ref-list",
    "bio",
    "notes",
    "permissions",
    "funding-group",
}

# Tags whose text we keep as candidate main-results indicators (lower priority penalties).
_NON_MAIN_TITLE_RE = re.compile(
    r"\b(?:rationale and design|design and rationale|study protocol|trial protocol|protocol for|"
    r"design of the|rationale, design|baseline characteristics of|study design|"
    r"pooled analysis|meta-analysis|systematic review|editorial|commentary|letter to|"
    r"corrigendum|erratum|reply to|response to|author reply|secondary analysis|post-?hoc|"
    r"sub-?study|ancillary study|cost-effectiveness|biomarker|genetic|imaging substudy|"
    r"economic evaluation|patient perspective|qualitative interview)\b",
    re.IGNORECASE,
)
_MAIN_RESULTS_TITLE_RE = re.compile(
    r"\b(?:randomized|randomised|double-blind|placebo-controlled|open-label|trial|"
    r"phase\s+(?:1|2|3|4|i|ii|iii|iv)|efficacy|safety|effects? of|outcomes?|"
    r"clinical trial|multicenter|multicentre|primary results|results of)\b",
    re.IGNORECASE,
)
_NON_MAIN_PUBTYPES = {
    "Editorial",
    "Comment",
    "Letter",
    "Review",
    "Meta-Analysis",
    "Systematic Review",
    "Published Erratum",
    "Retracted Publication",
    "Retraction of Publication",
    "Clinical Trial Protocol",
    "Practice Guideline",
    "Guideline",
    "News",
    "Biography",
    "Historical Article",
}


class PoliteClient:
    """Rate-limited HTTP GET client that halts immediately on 429/403 refusal."""

    def __init__(self, min_delay: float = MIN_DELAY_SEC) -> None:
        self._min_delay = min_delay
        self._last_ts = 0.0

    def get_bytes(self, url: str, timeout: int = 30) -> bytes:
        """Fetch raw bytes politely, raising immediately on HTTP 429/403."""
        wait = self._min_delay - (time.monotonic() - self._last_ts)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                self._last_ts = time.monotonic()
                return resp.read()
        except urllib.error.HTTPError as exc:
            self._last_ts = time.monotonic()
            if exc.code in (429, 403):
                raise RuntimeError(f"Stopped immediately: HTTP {exc.code} from {url}") from exc
            if exc.code == 404:
                return b""
            raise


def _clean_text(text: str) -> str:
    return WS_RE.sub(" ", EMAIL_RE.sub("[email-removed]", text)).strip()


def _elem_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    parts: list[str] = []
    for node in elem.iter():
        tag = node.tag.split("}")[-1]
        if tag in _DROP_TAGS:
            continue
        if node.text:
            parts.append(node.text)
        if node.tail and node is not elem:
            parts.append(node.tail)
    return _clean_text(" ".join(parts))


def _local_tag(elem: ET.Element) -> str:
    return elem.tag.split("}")[-1]


def _prune_dropped_tags(root: ET.Element) -> None:
    for parent in list(root.iter()):
        for child in list(parent):
            if _local_tag(child) in _DROP_TAGS:
                parent.remove(child)


def draw_sample_100() -> list[dict[str, Any]]:
    """Draw the pre-registered 100-study sample from the 700 main-HF posted-results cohort."""
    trials = json.loads(TRIALS_PATH.read_text(encoding="utf-8"))
    main_700 = sorted(
        (
            t
            for t in trials
            if t.get("in_posted_results_cohort") and t.get("heart_failure_is_main_condition") == "yes"
        ),
        key=lambda t: t["nct_id"],
    )
    if len(main_700) != 700:
        raise RuntimeError(f"Expected 700 main-HF posted-results trials, got {len(main_700)}")
    return random.Random(SAMPLE_SEED).sample(main_700, SAMPLE_SIZE)


def load_saved_refs(target_ids: set[str]) -> dict[str, list[dict[str, str]]]:
    """Load PMID + reference type from raw_studies.jsonl.gz (no citation author strings kept)."""
    refs_by_id: dict[str, list[dict[str, str]]] = {nct: [] for nct in target_ids}
    with gzip.open(RAW_STUDIES_PATH, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            ps = rec.get("protocolSection", {})
            nct = ps.get("identificationModule", {}).get("nctId")
            if nct not in target_ids:
                continue
            for r in ps.get("referencesModule", {}).get("references", []):
                pmid = str(r.get("pmid", "")).strip()
                if pmid.isdigit():
                    refs_by_id[nct].append({"pmid": pmid, "ref_type": str(r.get("type", "NONE"))})
    return refs_by_id


def esearch_pubmed(client: PoliteClient, nct_id: str) -> tuple[list[str], str]:
    """Query PubMed for both [si] secondary-ID and exact phrase matches."""
    q = urllib.parse.quote(f'{nct_id}[si] OR "{nct_id}"')
    url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term={q}&retmode=json&retmax=200"
    data = json.loads(client.get_bytes(url).decode("utf-8"))
    ids = [str(x) for x in data.get("esearchresult", {}).get("idlist", []) if str(x).isdigit()]
    return ids, "si_or_text" if ids else "none"


def efetch_pubmed_metadata(client: PoliteClient, pmids: list[str]) -> dict[str, dict[str, Any]]:
    """Fetch PubMed XML in batches and return author-free, email-free metadata per PMID."""
    out: dict[str, dict[str, Any]] = {}
    unique = sorted(set(p for p in pmids if p.isdigit()))
    for i in range(0, len(unique), 80):
        batch = unique[i : i + 80]
        url = (
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
            f"?db=pubmed&id={','.join(batch)}&retmode=xml"
        )
        raw = client.get_bytes(url, timeout=45)
        if not raw:
            continue
        root = ET.fromstring(raw)
        for art in root.findall(".//PubmedArticle"):
            pmid_el = art.find("./MedlineCitation/PMID")
            if pmid_el is None or not pmid_el.text:
                continue
            pmid = pmid_el.text.strip()
            title = _clean_text("".join(art.find("./MedlineCitation/Article/ArticleTitle").itertext())) if art.find("./MedlineCitation/Article/ArticleTitle") is not None else ""
            journal = _clean_text("".join(art.find("./MedlineCitation/Article/Journal/ISOAbbreviation").itertext())) if art.find("./MedlineCitation/Article/Journal/ISOAbbreviation") is not None else ""
            if not journal:
                jt = art.find("./MedlineCitation/Article/Journal/Title")
                journal = _clean_text("".join(jt.itertext())) if jt is not None else ""
            year = None
            y_el = art.find("./MedlineCitation/Article/Journal/JournalIssue/PubDate/Year")
            if y_el is not None and y_el.text and y_el.text.strip().isdigit():
                year = int(y_el.text.strip())
            else:
                md_el = art.find("./MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate")
                if md_el is not None and md_el.text:
                    ym = re.search(r"(19|20)\d{2}", md_el.text)
                    if ym:
                        year = int(ym.group(0))
            pub_types = [
                _clean_text("".join(pt.itertext()))
                for pt in art.findall("./MedlineCitation/Article/PublicationTypeList/PublicationType")
                if "".join(pt.itertext()).strip()
            ]
            abs_parts = [
                _clean_text("".join(ab.itertext()))
                for ab in art.findall("./MedlineCitation/Article/Abstract/AbstractText")
            ]
            abstract = _clean_text(" ".join(p for p in abs_parts if p))
            pmcid = None
            doi = None
            for aid in art.findall("./PubmedData/ArticleIdList/ArticleId"):
                id_type = aid.attrib.get("IdType", "")
                val = (aid.text or "").strip()
                if id_type == "pmc" and val:
                    pmcid = val if val.upper().startswith("PMC") else f"PMC{val}"
                elif id_type == "doi" and val:
                    doi = val
            nct_accessions = sorted({
                (acc.text or "").strip().upper()
                for acc in art.findall(".//DataBankList/DataBank/AccessionNumberList/AccessionNumber")
                if (acc.text or "").strip().upper().startswith("NCT")
            })
            out[pmid] = {
                "pmid": pmid,
                "pmcid": pmcid,
                "doi": doi,
                "year": year,
                "journal": journal,
                "title": title,
                "pub_types": pub_types,
                "abstract": abstract[:3500],
                "nct_accessions": nct_accessions,
                "pubmed_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            }
    return out


def elink_pubmed_to_pmc(client: PoliteClient, pmids: list[str]) -> dict[str, str]:
    """Resolve PMIDs to PMCIDs using NCBI elink pubmed_pmc."""
    found: dict[str, str] = {}
    unique = sorted(set(p for p in pmids if p.isdigit()))
    for i in range(0, len(unique), 80):
        batch = unique[i : i + 80]
        url = (
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/elink.fcgi"
            f"?dbfrom=pubmed&db=pmc&linkname=pubmed_pmc&id={'&id='.join(batch)}&retmode=json"
        )
        raw = client.get_bytes(url, timeout=30)
        if not raw:
            continue
        data = json.loads(raw.decode("utf-8"))
        for ls in data.get("linksets", []):
            ids = ls.get("ids", [])
            if not ids:
                continue
            pmid = str(ids[0])
            for ldb in ls.get("linksetdbs", []):
                if ldb.get("linkname") == "pubmed_pmc" and ldb.get("links"):
                    found[pmid] = f"PMC{ldb['links'][0]}"
                    break
    return found


def score_candidate(nct_id: str, meta: dict[str, Any], ref_types: set[str], in_esearch: bool) -> int:
    """Rank candidate PMIDs to prioritize primary main-results papers for `nct_id`."""
    score = 0
    title = meta.get("title", "")
    abstract = meta.get("abstract", "")
    pub_types = set(meta.get("pub_types", []))
    ncts = set(meta.get("nct_accessions", []))

    if nct_id in ncts:
        score += 5
    elif nct_id.upper() in abstract.upper():
        score += 4
    if "RESULT" in ref_types:
        score += 6
    if "DERIVED" in ref_types:
        score += 2
    if in_esearch:
        score += 2
    if "BACKGROUND" in ref_types and "RESULT" not in ref_types and nct_id not in ncts:
        score -= 4
    if ncts and nct_id not in ncts:
        score -= 6
    if pub_types & {"Randomized Controlled Trial", "Clinical Trial", "Clinical Trial, Phase I", "Clinical Trial, Phase II", "Clinical Trial, Phase III", "Clinical Trial, Phase IV"}:
        score += 3
    if pub_types & _NON_MAIN_PUBTYPES:
        score -= 7
    if _MAIN_RESULTS_TITLE_RE.search(title):
        score += 2
    if _NON_MAIN_TITLE_RE.search(title):
        score -= 6
    if re.search(r"\b(?:results|conclusions|primary endpoint|enrolled|randomized|randomised|screened)\b", abstract, re.IGNORECASE):
        score += 2
    return score


def parse_pmc_xml(raw_xml: bytes, pmcid: str, source_endpoint: str) -> dict[str, Any] | None:
    """Parse PMC/Europe PMC XML into author-free, email-free sections, tables, and captions."""
    if not raw_xml:
        return None
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return None
    article = root if _local_tag(root) == "article" else root.find(".//article")
    if article is None:
        return None
    body = article.find(".//body")
    if body is None:
        return None

    _prune_dropped_tags(article)

    title_el = article.find(".//article-meta/title-group/article-title")
    title = _clean_text("".join(title_el.itertext())) if title_el is not None else ""
    abs_el = article.find(".//article-meta/abstract")
    abstract = _clean_text("".join(abs_el.itertext())) if abs_el is not None else ""

    # Iterate direct children of <body> in document order so leading <p> blocks are kept.
    body_sections: list[dict[str, str]] = []
    loose_parts: list[str] = []

    def _flush_loose() -> None:
        if loose_parts:
            body_sections.append({"heading": "Body", "text": _clean_text(" ".join(loose_parts))})
            loose_parts.clear()

    for child in body:
        tag = _local_tag(child)
        if tag == "sec":
            _flush_loose()
            st = child.find("./title")
            heading = _clean_text("".join(st.itertext())) if st is not None else "Section"
            parts: list[str] = []
            for sub in child.iter():
                stag = _local_tag(sub)
                if stag in ("p", "title") and sub is not st:
                    txt = _clean_text("".join(sub.itertext()))
                    if txt:
                        parts.append(txt)
            body_sections.append({"heading": heading, "text": _clean_text(" ".join(parts))})
        elif tag == "p":
            txt = _clean_text("".join(child.itertext()))
            if txt:
                loose_parts.append(txt)
        else:
            txt = _clean_text(" ".join(child.itertext()))
            if txt:
                loose_parts.append(txt)
    _flush_loose()

    body_len = sum(len(s["text"]) for s in body_sections)
    if body_len < 300:
        return None

    tables: list[dict[str, str]] = []
    for tw in article.findall(".//table-wrap"):
        lbl = tw.find("./label")
        cap = tw.find("./caption")
        tables.append({
            "label": _clean_text("".join(lbl.itertext())) if lbl is not None else "Table",
            "caption": _clean_text("".join(cap.itertext())) if cap is not None else "",
            "text": _clean_text(" ".join(tw.itertext()))[:6000],
        })

    figures: list[dict[str, str]] = []
    for fg in article.findall(".//fig"):
        lbl = fg.find("./label")
        cap = fg.find("./caption")
        cap_txt = _clean_text("".join(cap.itertext())) if cap is not None else ""
        fg_txt = _clean_text(" ".join(fg.itertext()))[:3000]
        if cap_txt or fg_txt:
            figures.append({
                "label": _clean_text("".join(lbl.itertext())) if lbl is not None else "Figure",
                "caption": cap_txt[:3000],
                "text": fg_txt,
            })

    full_joined = " ".join([abstract] + [s["text"] for s in body_sections] + [f["caption"] for f in figures])
    supp_hits = sorted(set(m.group(0) for m in SUPPLEMENT_RE.finditer(full_joined)))[:10]

    return {
        "pmcid": pmcid,
        "pmc_url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        "source_endpoint": source_endpoint,
        "pmc_xml_sha256": hashlib.sha256(raw_xml).hexdigest(),
        "article_title": title,
        "abstract": abstract[:4000],
        "body_sections": body_sections,
        "tables": tables,
        "figures": figures,
        "body_chars": body_len,
        "mentions_external_supplement_flow": bool(supp_hits),
        "supplement_mentions": supp_hits,
    }


def parse_bioc_json(raw_json: bytes, pmcid: str) -> dict[str, Any] | None:
    """Parse PMC OA BioC JSON fallback into author-free, email-free sections/tables/figures."""
    if not raw_json:
        return None
    try:
        payload = json.loads(raw_json.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    docs = payload[0].get("documents", []) if isinstance(payload, list) and payload else payload.get("documents", [])
    if not docs:
        return None
    passages = docs[0].get("passages", [])
    skip_secs = {"REF", "AUTH_CONT", "ACK_FUND", "COMP_INT", "SUPPL"}
    title = ""
    abstract_parts: list[str] = []
    body_sections: list[dict[str, str]] = []
    tables: list[dict[str, str]] = []
    figures: list[dict[str, str]] = []
    for p in passages:
        inf = p.get("infons", {})
        stype = str(inf.get("section_type", "")).upper()
        ptype = str(inf.get("type", "")).lower()
        txt = _clean_text(str(p.get("text", "")))
        if not txt or stype in skip_secs:
            continue
        if stype == "TITLE" and not title:
            title = txt
        elif stype == "ABSTRACT":
            abstract_parts.append(txt)
        elif stype == "TABLE":
            tables.append({"label": str(inf.get("id", "Table")), "caption": "", "text": txt[:6000]})
        elif stype == "FIG":
            figures.append({"label": str(inf.get("id", "Figure")), "caption": txt[:3000], "text": txt[:3000]})
        elif "front" not in ptype:
            body_sections.append({"heading": stype or "Section", "text": txt})
    body_len = sum(len(s["text"]) for s in body_sections)
    if body_len < 300:
        return None
    abstract = _clean_text(" ".join(abstract_parts))
    full_joined = " ".join([abstract] + [s["text"] for s in body_sections] + [f["caption"] for f in figures])
    supp_hits = sorted(set(m.group(0) for m in SUPPLEMENT_RE.finditer(full_joined)))[:10]
    return {
        "pmcid": pmcid,
        "pmc_url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        "source_endpoint": "ncbi_pmc_oa_bioc_json",
        "pmc_xml_sha256": hashlib.sha256(raw_json).hexdigest(),
        "article_title": title,
        "abstract": abstract[:4000],
        "body_sections": body_sections,
        "tables": tables,
        "figures": figures,
        "body_chars": body_len,
        "mentions_external_supplement_flow": bool(supp_hits),
        "supplement_mentions": supp_hits,
    }


def fetch_pmc_full_text(client: PoliteClient, pmcid: str) -> dict[str, Any] | None:
    """Fetch free PMC full-text XML via NCBI efetch only; stop immediately on 429/403."""
    pmc_num = pmcid.upper().removeprefix("PMC")
    if not pmc_num.isdigit():
        return None
    norm_pmcid = f"PMC{pmc_num}"
    url_ncbi = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id={pmc_num}&retmode=xml"
    return parse_pmc_xml(client.get_bytes(url_ncbi, timeout=45), norm_pmcid, "ncbi_pmc_efetch")


def cmd_fetch(out_candidates: Path) -> None:
    """Sample 100 main-HF trials, query PubMed + PMC metadata politely, and save scrubbed candidates."""
    sample = draw_sample_100()
    target_ids = {t["nct_id"] for t in sample}
    saved_refs = load_saved_refs(target_ids)
    client = PoliteClient()

    esearch_hits: dict[str, list[str]] = {}
    esearch_mode: dict[str, str] = {}
    all_pmids: set[str] = set()

    print(f"Sampling complete: {len(sample)} trials (seed={SAMPLE_SEED}). Querying PubMed esearch...")
    for idx, t in enumerate(sample, 1):
        nct = t["nct_id"]
        ids, mode = esearch_pubmed(client, nct)
        esearch_hits[nct] = ids
        esearch_mode[nct] = mode
        all_pmids.update(ids)
        for ref in saved_refs.get(nct, []):
            all_pmids.add(ref["pmid"])
        if idx % 20 == 0 or idx == len(sample):
            print(f"  esearch {idx}/{len(sample)} (unique PMIDs so far: {len(all_pmids)})")

    print(f"Fetching PubMed metadata for {len(all_pmids)} unique PMIDs...")
    meta_by_pmid = efetch_pubmed_metadata(client, sorted(all_pmids))
    print(f"Fetched metadata for {len(meta_by_pmid)} PMIDs. Checking elink pubmed_pmc...")
    elink_pmc = elink_pubmed_to_pmc(client, sorted(meta_by_pmid.keys()))
    for pmid, pmcid in elink_pmc.items():
        if pmid in meta_by_pmid and not meta_by_pmid[pmid].get("pmcid"):
            meta_by_pmid[pmid]["pmcid"] = pmcid

    rows: list[dict[str, Any]] = []
    for t in sample:
        nct = t["nct_id"]
        ref_map: dict[str, set[str]] = {}
        for ref in saved_refs.get(nct, []):
            ref_map.setdefault(ref["pmid"], set()).add(ref["ref_type"])
        es_set = set(esearch_hits.get(nct, []))
        cand_pmids = sorted(es_set | set(ref_map.keys()))
        candidates: list[dict[str, Any]] = []
        for pmid in cand_pmids:
            meta = meta_by_pmid.get(pmid)
            if meta is None:
                continue
            rtypes = ref_map.get(pmid, set())
            sc = score_candidate(nct, meta, rtypes, pmid in es_set)
            candidates.append({
                "pmid": pmid,
                "pmcid": meta["pmcid"],
                "doi": meta["doi"],
                "year": meta["year"],
                "journal": meta["journal"],
                "title": meta["title"],
                "pub_types": meta["pub_types"],
                "abstract": meta["abstract"],
                "nct_accessions": meta["nct_accessions"],
                "ref_types": sorted(rtypes),
                "in_esearch": pmid in es_set,
                "score": sc,
                "pubmed_url": meta["pubmed_url"],
            })
        candidates.sort(key=lambda c: (-c["score"], c["year"] or 9999, int(c["pmid"])))
        rows.append({
            "nct_id": nct,
            "acronym": t.get("acronym"),
            "name": t.get("name"),
            "study_type": t.get("study_type"),
            "lead_sponsor_class": t.get("lead_sponsor_class"),
            "us_only": t.get("us_only"),
            "people_enrolled": t.get("people_enrolled"),
            "primary_completion_date": t.get("primary_completion_date"),
            "results_first_post_date": t.get("results_first_post_date"),
            "esearch_mode": esearch_mode[nct],
            "n_candidates": len(candidates),
            "candidates": candidates,
        })

    out_candidates.parent.mkdir(parents=True, exist_ok=True)
    out_candidates.write_text(json.dumps({
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": SAMPLE_SEED,
        "n_trials": len(rows),
        "trials": rows,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_with_cand = sum(1 for r in rows if r["n_candidates"] > 0)
    n_with_pmc = sum(1 for r in rows if any(c["pmcid"] for c in r["candidates"]))
    print(f"Wrote {out_candidates}: {n_with_cand}/100 trials have >=1 PMID, {n_with_pmc}/100 have >=1 candidate PMCID")


def cmd_fetch_pmc(selection_json: Path, out_corpus: Path) -> None:
    """Fetch scrubbed free PMC full texts for approved main-results PMIDs and write JSON corpus."""
    sel = json.loads(selection_json.read_text(encoding="utf-8"))
    client = PoliteClient()
    records: list[dict[str, Any]] = []
    counts = {"no_main_results_paper_found": 0, "paper_found_no_free_pmc_full_text": 0, "pmc_full_text_read": 0}

    for idx, item in enumerate(sel["trials"], 1):
        nct = item["nct_id"]
        pmid = item.get("selected_pmid")
        pmcid = item.get("selected_pmcid")
        rec: dict[str, Any] = {
            "nct_id": nct,
            "selected_pmid": pmid,
            "selected_pmcid": pmcid,
            "selected_year": item.get("selected_year"),
            "selected_journal": item.get("selected_journal"),
            "selected_title": _clean_text(item.get("selected_title") or ""),
            "pubmed_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else None,
            "selection_note": item.get("selection_note"),
            "outcome_group": None,
            "pmc_article": None,
        }
        if not pmid:
            rec["outcome_group"] = "no_main_results_paper_found"
        elif not pmcid:
            rec["outcome_group"] = "paper_found_no_free_pmc_full_text"
        else:
            parsed = fetch_pmc_full_text(client, pmcid)
            if parsed is None:
                rec["outcome_group"] = "paper_found_no_free_pmc_full_text"
                rec["selection_note"] = (rec["selection_note"] or "") + " | PMCID present in PubMed, publisher restricts full-text XML via NCBI PMC efetch"
            else:
                rec["outcome_group"] = "pmc_full_text_read"
                rec["pmc_article"] = parsed
        counts[rec["outcome_group"]] += 1
        records.append(rec)
        if idx % 15 == 0 or idx == len(sel["trials"]):
            print(f"  processed {idx}/{len(sel['trials'])} -> {counts}")

    out_corpus.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps({"fetched_at_utc": datetime.now(timezone.utc).isoformat(), "seed": SAMPLE_SEED, "counts": counts, "trials": records}, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    out_corpus.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    print(f"Wrote {out_corpus} (sha256={sha}) | counts={counts}")


def main() -> None:
    """CLI entrypoint for Part 4 PubMed and free PMC corpus collection."""
    parser = argparse.ArgumentParser(description="Fetch PubMed metadata and free PMC XML for 100 main-HF studies.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_fetch = sub.add_parser("fetch-candidates", help="Query PubMed esearch/efetch/elink for 100 sampled trials.")
    p_fetch.add_argument("--out", type=Path, required=True)
    p_pmc = sub.add_parser("fetch-pmc", help="Fetch free PMC full-text XML for approved selections.")
    p_pmc.add_argument("--selection", type=Path, required=True)
    p_pmc.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.cmd == "fetch-candidates":
        cmd_fetch(args.out)
    elif args.cmd == "fetch-pmc":
        cmd_fetch_pmc(args.selection, args.out)


if __name__ == "__main__":
    main()
