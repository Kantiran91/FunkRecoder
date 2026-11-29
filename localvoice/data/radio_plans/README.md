# Nachladbare Funkrufnamenpläne

Jedes Bundesland liegt in einem eigenen Unterordner. Mitgelieferte Pläne befinden sich hier;
eigene oder aktualisierte Pläne können ohne Programmänderung im Anwendungsdatenordner unter
`radio_plans/<kennung>/organizations/<organisation>/keywords.csv` abgelegt werden. Sie erscheinen anschließend in den
Einstellungen unter **Funkrufnamenplan**.

Jede `keywords.csv` enthält die Spalten `organization` und `keywords`. Mehrere erkannte
Schreibweisen werden mit `|` getrennt. Ältere flache `organizations.csv`-Pakete werden weiterhin
gelesen, neue Pakete sollen jedoch Organisationen in eigenen Unterordnern führen.

`teilkennzahlen.csv` enthält die belegten, für die Spracherkennung relevanten zweiten
Teilkennzahlen, Abkürzungen und Suchstichwörter. Weitere landesspezifische Datenpakete verwenden
dasselbe Schema.

Quelle des Baden-Württemberg-Pakets: Innenministerium Baden-Württemberg,
„Funkrufnamen- und OPTA-Plan der nichtpolizeilichen BOS in Baden-Württemberg“, Stand Februar
2023, insbesondere Abschnitt 2.1.2 sowie Anhänge 1 und 2:
https://digitalfunk.baden-wuerttemberg.de/fileadmin/user_upload/Downloadportal/Regelungen_zum_Betriebshandbuch/Funkrufnamen-_und_OPTA-Plan_neues_Layout.pdf
