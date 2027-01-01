# CARis

Lokale PDF-Schwärzung für Windows x64. Mit CARis lassen sich Namen, Adressen und eigene Suchbegriffe über alle Seiten einer PDF suchen und vor dem Export überprüfen.

**Version 0.1.0 · Prototyp.** Ein Treffer kann fehlen oder falsch markiert sein. Vor einer Weitergabe alle Seiten einschließlich der Bilder prüfen und die fertige Datei mit dem Original vergleichen.

## Arbeiten mit CARis

1. PDF öffnen oder die fiktive Musterakte ausprobieren. Bekannte Namen und andere Begriffe getrennt eingeben, jeweils einen Eintrag pro Zeile.
2. In der fortlaufenden Seitenansicht Treffer prüfen. Weitere Wörter markieren und mit Strg+C und Strg+V in der Prüfleiste suchen. Bei Wortteilen die gewünschten vollständigen Wörter auswählen.
3. Fehlende Stellen mit einem Rahmen markieren. Ein Rechtsklick öffnet das Kontextmenü. Strg+Z macht eine Änderung rückgängig.
4. Seiten nach der Sichtprüfung bestätigen. In der Exportvorschau das Ergebnis kontrollieren und mit Strg+S die PDF speichern.

Aus Musterakte.pdf wird standardmäßig Musterakte_geschwärzt.pdf. Dateiname und Zielordner sind frei wählbar. Auch der Dateiname kann persönliche Angaben enthalten. Die Anwendung erzeugt eine einzelne PDF. Bearbeitbare Entscheidungen bleiben nur während der Sitzung verfügbar.

## Verarbeitung

CARis rendert die Seiten mit 200 dpi, schwärzt ausgewählte Bildbereiche und erzeugt eine neue Bild-PDF. Textsuche, Formulare und digitale Signaturen gehen dabei verloren. Die technische Prüfung kontrolliert die Bilddaten und die Übereinstimmung mit der Vorschau. Die inhaltliche Kontrolle bleibt beim Anwender. Windows-OCR kann optional lokal nach Text in Bildern suchen. Die Erkennung hängt von den installierten Sprachpaketen und der Bildqualität ab.

## Aus dem Quellcode starten

Windows x64, Python 3.13 und PowerShell. In einem frischen Klon ausführen.

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe demo_akte.py
    .\.venv\Scripts\python.exe desktop.py

Das Beispiel wird mit lokal verfügbaren Windows-Schriften erzeugt. Nur synthetische Daten für Tests verwenden.

## Installer bauen

In einer aktivierten virtuellen Umgebung mit Inno Setup 6 und ISCC.exe im Suchpfad ausführen.

    python -m pip install -r requirements-build.txt
    .\build.ps1

Alternativ akzeptiert build.ps1 den Parameter -Compiler mit dem vollständigen Pfad zu ISCC.exe. Das Skript führt die Tests aus, baut die Anwendung mit PyInstaller und prüft das Paket mit --self-test. Das Ergebnis liegt unter installer. Der Build ist unsigniert.

## Komponenten

Die grafische Oberfläche nutzt PySide6 und Qt. PyMuPDF verarbeitet PDFs. Die optionale Windows-Texterkennung ist über PyWinRT angebunden. Für die verwendeten Komponenten gelten die jeweiligen Lizenzbedingungen.
