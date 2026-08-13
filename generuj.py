#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generátor statické úřední desky DESÚ.

Vstup:  HTML výpis ze stránky eDeskaAktualni.jsp (všechny záznamy na jedné stránce)
Výstup: kompletní statický web (přehled, Ke dni, Hledat, detaily, manifest příloh)

Použití:
    python3 generuj.py vstup.html vystupni_adresar
"""

import sys, os, re, html, json, shutil, datetime

# ---------------------------------------------------------------- parsování

def parse(path):
    s = open(path, encoding="utf-8").read()

    stav = re.search(r"Úřední deska - Stav k\s*\n?\s*(\d{2}\.\d{2}\.\d{4})", s)
    stav_k = stav.group(1) if stav else ""

    strank = re.search(r"<span>(\d+) - (\d+) z (\d+)</span>", s)
    if strank and strank.group(2) != strank.group(3):
        sys.exit(
            f"CHYBA: výpis obsahuje jen {strank.group(2)} z {strank.group(3)} záznamů.\n"
            f"Přepni na stránce 'záznamů na stránku' na 100 a zkopíruj HTML znovu."
        )

    tbody = s[s.find('<table class="content edeska-vypis-vyveseni">'):]
    zaznamy = []
    for r in re.findall(r"<tr>(.*?)</tr>", tbody, re.S):
        if "detailId" not in r:
            continue
        kat = re.search(r'edeska-sloupec-kategorie">\s*(.*?)\s*</td>', r, re.S)
        naz = re.search(r'<a class="detail" href="eDeskaDetail\.jsp\?detailId=(\d+)">\s*(.*?)\s*</a>', r, re.S)
        zn = re.search(r'edeska-sloupec-znacka">\s*(.*?)\s*</td>', r, re.S)
        dt = re.findall(r'edeska-sloupec-zverejnit">\s*(\d{2}\.\d{2}\.\d{4})\s*</td>', r)
        prilohy = [
            {"id": pid, "nazev": html.unescape(nm.strip()), "velikost": vel.strip()}
            for pid, nm, vel in re.findall(
                r'<a class="download" href="download\.jsp\?idPriloha=(\d+)">\s*(.*?)\s*</a>\s*\(([^)]*)\)', r, re.S)
        ]
        zaznamy.append({
            "id": naz.group(1),
            "kategorie": html.unescape(kat.group(1).strip()) if kat else "",
            "nazev": html.unescape(naz.group(2).strip()),
            "znacka": html.unescape(zn.group(1).strip()) if zn else "",
            "od": dt[0] if dt else "",
            "do": dt[1] if len(dt) > 1 else "",
            "prilohy": prilohy,
        })
    return stav_k, zaznamy


def iso(d):
    """12.08.2026 -> 2026-08-12 (pro řazení a porovnávání v JS)"""
    if not d:
        return ""
    dd, mm, rr = d.split(".")
    return f"{rr}-{mm}-{dd}"

# ---------------------------------------------------------------- šablony

CSS_DOPLNEK = """
/* --- Doplňky statické verze; základ je převzat z eDeska.css beze změny --- */
.uradni-hlavicka {
    background: __BARVA__;
    margin: 0 0 18px;
    padding: 14px 20px;
}
.uradni-hlavicka__odkaz {
    display: block;
    text-decoration: none;
    color: #FFFFFF;
    max-width: 1200px;
}
.uradni-hlavicka__znak {
    height: 52px;
    width: 52px;
    display: inline-block;
    vertical-align: middle;
    margin-right: 16px;
}
.uradni-hlavicka__texty {
    display: inline-block;
    vertical-align: middle;
}
.uradni-hlavicka__nazev {
    display: block;
    font-size: 17px;
    font-weight: bold;
    line-height: 1.25;
    color: #FFFFFF;
}
.uradni-hlavicka__podnazev {
    display: block;
    font-size: 13px;
    font-weight: normal;
    color: #E4ECF5;
}
.uradni-hlavicka__odkaz:hover .uradni-hlavicka__nazev { text-decoration: underline; }
.uradni-hlavicka__odkaz:focus { outline: 2px solid #FFFFFF; outline-offset: 3px; }
@media (max-width: 600px) {
    .uradni-hlavicka { padding: 10px 14px; }
    .uradni-hlavicka__znak { height: 40px; width: 40px; margin-right: 12px; }
    .uradni-hlavicka__nazev { font-size: 15px; }
}

.static-notice {
    background: #FEF3CD;
    border: 1px solid #FFC107;
    color: #856404;
    padding: 8px 12px;
    margin-bottom: 12px;
    font-size: 8pt;
}
table.content th.content, table.content td.content { text-align: left; }
table.content th.content { padding-left: 10px; }
.edeska-sloupec-zverejnit { white-space: nowrap; }
a.detail:focus, a.download:focus, a.navigation:focus {
    outline: 2px solid #324782;
    outline-offset: 1px;
}
.edeska-strankovani { font-size: 8pt; color: #324782; }
caption.sr-only {
    position: absolute; width: 1px; height: 1px;
    overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap;
}
"""

# --- konfigurace hlavičky (uprav podle vizuálu webu DESÚ) ---
HLAVICKA_NAZEV   = "Dopravní a energetický stavební úřad"
HLAVICKA_PODNAZEV = "Úřední deska"
HLAVICKA_BARVA   = "#2362A2"
HLAVICKA_ZNAK    = "znak.svg"   # soubor v kořeni webu; když chybí, zobrazí se jen text
HLAVICKA_ODKAZ   = "https://www.desu.gov.cz/"


def hlavicka(titul, aktivni, hloubka=0):
    p = "../" * hloubka
    if aktivni == "Aktuální":
        bunky = '        <td class="navigation" style="width:100%"><strong>Aktuální</strong></td>\n'
    else:
        bunky = f'        <td class="navigation" style="width:100%"><a class="navigation" href="{p}index.html">Aktuální</a></td>\n'
    return f"""<!DOCTYPE html>
<html lang="cs-CZ">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titul}</title>
<link rel="stylesheet" type="text/css" href="{p}css/eDeska.css">
</head>
<body>
<header class="uradni-hlavicka">
  <a class="uradni-hlavicka__odkaz" href="{HLAVICKA_ODKAZ}">
    <img class="uradni-hlavicka__znak" src="{p}{HLAVICKA_ZNAK}" alt="Státní znak České republiky">
    <span class="uradni-hlavicka__texty">
      <span class="uradni-hlavicka__nazev">{HLAVICKA_NAZEV}</span>
      <span class="uradni-hlavicka__podnazev">{HLAVICKA_PODNAZEV}</span>
    </span>
  </a>
</header>
<h1 class="common">{titul}</h1>
<table class="navigation">
    <tr>
{bunky}    </tr>
</table>
<br>
"""

PATICKA = """
</body>
</html>
"""

def notice(text):
    return f'<div class="static-notice" role="status">{text}</div>\n'

# ---------------------------------------------------------------- generování

def gen(vstup, vystup, poznamka, domena=None):
    stav_k, zaznamy = parse(vstup)
    if os.path.isdir(vystup):
        shutil.rmtree(vystup)
    os.makedirs(os.path.join(vystup, "css"))
    os.makedirs(os.path.join(vystup, "detail"))
    os.makedirs(os.path.join(vystup, "prilohy"))

    # data pro klientskou logiku
    data = [{
        "id": z["id"], "kategorie": z["kategorie"], "nazev": z["nazev"],
        "znacka": z["znacka"], "od": z["od"], "do": z["do"],
        "odIso": iso(z["od"]), "doIso": iso(z["do"]),
        "prilohy": z["prilohy"],
    } for z in zaznamy]

    with open(os.path.join(vystup, "data.js"), "w", encoding="utf-8") as f:
        f.write("window.EDESKA = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n")
        f.write(f'window.EDESKA_SNAPSHOT = "{stav_k}";\n')

    # CSS
    css = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "eDeska.css"), encoding="utf-8").read()
    with open(os.path.join(vystup, "css", "eDeska.css"), "w", encoding="utf-8") as f:
        f.write(css + "\n" + CSS_DOPLNEK.replace("__BARVA__", HLAVICKA_BARVA))

    # ---- společný skript pro výpis
    vypis_js = """
<script src="data.js"></script>
<script>
(function () {
  function dnesIso(d) {
    var x = d || new Date();
    return x.getFullYear() + "-" +
      String(x.getMonth() + 1).padStart(2, "0") + "-" +
      String(x.getDate()).padStart(2, "0");
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function radek(z) {
    var pr = z.prilohy.map(function (p) {
      return '<a class="download" href="prilohy/' + p.id + '-' + esc(p.nazev) + '">' +
             esc(p.nazev) + '</a> (' + esc(p.velikost) + ')';
    }).join("<br>");
    return '<tr>' +
      '<td class="content edeska-sloupec-kategorie">' + esc(z.kategorie) + '</td>' +
      '<td class="content edeska-sloupec-nazev"><a class="detail" href="detail/' + z.id + '.html">' + esc(z.nazev) + '</a></td>' +
      '<td class="content edeska-sloupec-znacka">' + esc(z.znacka) + '</td>' +
      '<td class="content edeska-sloupec-zverejnit">' + esc(z.od) + '</td>' +
      '<td class="content edeska-sloupec-zverejnit">' + esc(z.do) + '</td>' +
      '<td class="content edeska-sloupec-dokument">' + pr + '</td>' +
      '</tr>';
  }
  window.vykresli = function (seznam, kIso) {
    var t = document.getElementById("vypis");
    var pocet = document.getElementById("pocet");
    seznam = seznam.slice().sort(function (a, b) {
      return b.odIso.localeCompare(a.odIso) || a.znacka.localeCompare(b.znacka);
    });
    if (!seznam.length) {
      t.innerHTML = '<tr><td class="content" colspan="6">Žádné vyvěšené dokumenty.</td></tr>';
    } else {
      t.innerHTML = seznam.map(radek).join("");
    }
    if (pocet) pocet.textContent = "1 - " + seznam.length + " z " + seznam.length;
  };
  window.aktualniKDatu = function (kIso) {
    kIso = kIso || dnesIso();
    return window.EDESKA.filter(function (z) {
      return (!z.odIso || z.odIso <= kIso) && (!z.doIso || z.doIso >= kIso);
    });
  };
  window.dnesIso = dnesIso;
})();
</script>
"""

    TABULKA = """
<table width="100%" class="edeska-strankovani">
  <tr><td><span id="pocet"></span></td><td align="right" id="stav"></td></tr>
</table>
<table class="content edeska-vypis-vyveseni">
  <caption class="sr-only">Seznam dokumentů vyvěšených na úřední desce</caption>
  <thead>
    <tr>
      <th class="content edeska-sloupec-kategorie" scope="col">Kategorie</th>
      <th class="content edeska-sloupec-nazev" scope="col">Název</th>
      <th class="content edeska-sloupec-znacka" scope="col">Číslo jednací</th>
      <th class="content edeska-sloupec-zverejnit" scope="col">Zveřejnit od data</th>
      <th class="content edeska-sloupec-zverejnit" scope="col">Zveřejnit do data</th>
      <th class="content edeska-sloupec-dokument" scope="col">Dokument</th>
    </tr>
  </thead>
  <tbody id="vypis"></tbody>
</table>
"""

    # ---- index.html (Aktuální)
    with open(os.path.join(vystup, "index.html"), "w", encoding="utf-8") as f:
        f.write(hlavicka("Úřední deska - Aktuální", "Aktuální"))
        if poznamka:
            f.write(notice(poznamka))
        f.write(TABULKA)
        f.write(vypis_js)
        f.write("""
<script>
  vykresli(aktualniKDatu());
  document.getElementById("stav").textContent = "Stav k " +
    new Date().toLocaleDateString("cs-CZ");
</script>
""")
        f.write(PATICKA)

    # ---- detaily
    for z in zaznamy:
        with open(os.path.join(vystup, "detail", z["id"] + ".html"), "w", encoding="utf-8") as f:
            f.write(hlavicka(f'Úřední deska - Detail vyvěšení', "Detail", hloubka=1))
            if poznamka:
                f.write(notice(poznamka))
            e = lambda x: html.escape(x or "")
            f.write(f"""
<div class="edeska-detail-blok-detail">
<h2 class="detail">Detail vyvěšení</h2>
<table class="detail" cellpadding="2" style="width: 50%">
  <tr><td class="detail" style="width: 10%">Oblast</td><td class="detail"></td></tr>
  <tr><td class="detail">Kategorie</td><td class="detail">{e(z['kategorie'])}</td></tr>
  <tr><td class="detail">Název</td><td class="detail">{e(z['nazev'])}</td></tr>
  <tr><td class="detail">Číslo jednací</td><td class="detail">{e(z['znacka'])}</td></tr>
  <tr><td class="detail">Původce</td><td class="detail">DESU &nbsp;Nábřeží Ludvíka Svobody 1222/12, 110 00 Praha 1</td></tr>
  <tr><td class="detail">Adresát</td><td class="detail">Dopravní a energetický stavební úřad, Úřední deska, IČO: 19139314 &nbsp;nábřeží Ludvíka Svobody 1222/12, 110 00 Praha - Nové Město, Czech Republic</td></tr>
  <tr><td class="detail">Stav</td><td class="detail">Vyvěšeno</td></tr>
</table>
<br>
</div>
""")
            radky = "".join(
                f'  <tr><td class="detail"><a class="download" href="../prilohy/{p["id"]}-{html.escape(p["nazev"])}">'
                f'{html.escape(p["nazev"])}</a> ({html.escape(p["velikost"])})</td></tr>\n'
                for p in z["prilohy"])
            f.write(f"""
<div class="edeska-detail-blok-obsah">
<h2 class="detail">Obsah vyvěšení</h2>
<table class="detail" cellpadding="2" style="width: 50%">
{radky}</table>
<br>
</div>

<div class="edeska-detail-blok-informace">
<h2 class="detail">Informace o vyvěšení a zveřejnění</h2>
<h3 class="detail">Úřední deska doručujícího orgánu</h3>
<table class="detail" cellpadding="2">
  <tr><td class="detail" style="min-width: 113px; width: 40%">Zveřejněno od</td><td class="detail"></td></tr>
  <tr><td class="detail">Zveřejněno do</td><td class="detail"></td></tr>
</table>
<br>
<h3 class="detail">Úřední deska - </h3>
<table class="detail" cellpadding="2">
  <tr><td class="detail" style="min-width: 113px; width: 40%">Zveřejněno od</td><td class="detail">{e(z['od'])}</td></tr>
  <tr><td class="detail">Má být vyvěšeno do</td><td class="detail">{e(z['do'])}</td></tr>
  <tr><td class="detail">Doručeno/Sejmuto</td><td class="detail"></td></tr>
</table>
<br>
<h3 class="detail">Zveřejněno způsobem umožňujícím dálkový přístup (Internet)</h3>
<table class="detail" cellpadding="2">
  <tr><td class="detail" style="min-width: 113px; width: 40%">Od</td><td class="detail">{e(z['od'])}</td></tr>
  <tr><td class="detail">Do</td><td class="detail"></td></tr>
</table>
</div>
""")
            f.write(PATICKA)

    # ---- znak do kořene webu
    znak_zdroj = os.path.join(os.path.dirname(os.path.abspath(__file__)), HLAVICKA_ZNAK)
    if os.path.isfile(znak_zdroj):
        shutil.copy(znak_zdroj, os.path.join(vystup, HLAVICKA_ZNAK))
    else:
        print(f"VAROVÁNÍ: {HLAVICKA_ZNAK} nenalezen vedle generátoru – hlavička bude bez znaku.")

    # ---- CNAME pro vlastní doménu na GitHub Pages
    if domena:
        with open(os.path.join(vystup, "CNAME"), "w", encoding="utf-8") as f:
            f.write(domena.strip() + "\n")

    # ---- manifest příloh ke stažení
    with open(os.path.join(vystup, "prilohy", "STAHNOUT.csv"), "w", encoding="utf-8") as f:
        f.write("idPriloha;zdrojova_adresa;ulozit_jako;ocekavana_velikost;cislo_jednaci\n")
        for z in zaznamy:
            for p in z["prilohy"]:
                f.write(f'{p["id"]};https://espis.desu.gov.cz/eDeska/download.jsp?idPriloha={p["id"]};'
                        f'{p["id"]}-{p["nazev"]};{p["velikost"]};{z["znacka"]}\n')

    # ---- kontrolní přehled
    pocet_pr = sum(len(z["prilohy"]) for z in zaznamy)
    if len(set(z["id"] for z in zaznamy)) != len(zaznamy):
        print("VAROVÁNÍ: ve výpisu jsou duplicitní ID záznamů!")
    print(f"Snapshot k datu:   {stav_k}")
    print(f"Záznamů:           {len(zaznamy)}")
    print(f"Příloh ke stažení: {pocet_pr}")
    print(f"Výstup:            {vystup}")
    if domena:
        print(f"CNAME:             {domena}")
    return zaznamy


def kontrola_rss(rss_path, zaznamy):
    """Nezávislá kontrola snapshotu proti RSS feedu.
    POZOR: RSS je oříznutý na 25 nejnovějších položek, proto se kontroluje
    jen to, že každá položka z RSS je i ve snapshotu (ne naopak)."""
    s = open(rss_path, encoding="utf-8").read()
    rss_ids = set(re.findall(r"<guid>(\d+)</guid>", s))
    nase = {z["id"] for z in zaznamy}
    chybi = rss_ids - nase
    print("\n--- Kontrola proti RSS ---")
    print(f"Položek v RSS: {len(rss_ids)} (feed je oříznutý, to je v pořádku)")
    if chybi:
        print(f"CHYBA: ve snapshotu chybí záznamy z RSS: {sorted(chybi)}")
        return False
    print("OK: všechny položky z RSS jsou ve snapshotu.")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    vstup = sys.argv[1]
    vystup = sys.argv[2]
    pozn = ("Z důvodu odstávky informačních systémů je úřední deska dočasně "
            "provozována ve zjednodušené podobě. Obsah odpovídá stavu k okamžiku odstávky.")
    domena = sys.argv[4] if len(sys.argv) > 4 else None
    zaznamy = gen(vstup, vystup, pozn, domena)
    if len(sys.argv) > 3:
        kontrola_rss(sys.argv[3], zaznamy)
