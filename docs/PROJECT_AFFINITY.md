# Opera+ Funding – modello multidimensionale (13 dicembre 2026)

## Requisiti approvati

- AFF-01: cinque ambiti: corsi, Magazine, Atlas, promozione culturale, sviluppo associativo. Profilo versionato in config/project_profile.json; nuove iniziative coerenti con la missione sono ammesse come ipotesi, non attività già realizzate.
- AFF-02: ogni opportunità (anche storica) riceve cinque punteggi 0–100; il valore complessivo è esattamente il massimo. Non è una probabilità di successo.
- AFF-03: nessuna modifica alle card della lista: unico indicatore, ordinamento e filtro di adeguatezza sul massimo. Dettaglio con cinque valori e motivazioni; filtro ambito nella barra esistente (almeno 40).
- AFF-04: la valutazione usa attività finanziabili e finalità prima di sintesi e titolo. Il titolo da solo è preliminare; beneficiari e requisiti non provano pertinenza progettuale. Un'unica dimensione forte è sufficiente; niente media.
- AFF-05: ammissibilità, vincoli, fattibilità, partenariato, stato, ID, fonti, revisioni documentali e ricevute di notifica restano distinti. Una precedente revisione negativa non viene cancellata: se emergono segnali nuovi, riesame individuale; nessuna candidatura certificata.
- AFF-06: riclassificazione di tutte le opportunità conservate a ogni scansione, con contatori e ID da riesaminare in scan-status.json. Revisione individuale successiva non equivale al ricalcolo automatico.
- AFF-07: email di nuove opportunità con ambiti almeno medi e valore massimo, senza rinotificare record storici.
- AFF-08: ampliare il censimento a editoria, dati/patrimonio digitale, cultura e turismo, non profit, sostegno ordinario e servizi in natura. Fonti da qualificare prima dell'attivazione; contributi in natura distinti da finanziamenti monetari, sponsorizzazioni richieste da terzi non interpretate come offerte a Opera+.
- AFF-09: profilo legale/finanziario invariato salvo dichiarazione confermata. Le attività avviate non dimostrano automaticamente esperienza pregressa richiesta da uno specifico bando.

## Calcolo v1

Regole deterministiche, non valutazione semantica integrale. Corrispondenza forte nelle attività: 90; finalità: 75; sintesi consultata: 60; titolo: 35. Corrispondenze deboli: 50/40/30/15. Senza fonte, attività e beneficiari documentati, massimo 74; se vi sono finalità o attività, il titolo da solo vale al massimo 15. Revisione individuale BASSA con nuovo segnale medio/alto: massimo 65 e coda di riesame. Avvisi informativi: zero. Nessuna corrispondenza: zero, non prova di inammissibilità. Fasce: alta 75–100, media 40–74, bassa 0–39 (informativa separata).
Il vecchio indicatore è conservato come giudizio operativo distinto, non visualizzato al posto del massimo. Le criticità documentali restano visibili.

## Fonti e verifiche successive

Riesaminare le fonti già censite e qualificare nuove pagine istituzionali. Esempi: Journalismfund Europe (giornalismo specialistico: verificare condizioni, non assumere che il Magazine sia una testata ammissibile); Digital Library MiC (distinguere appalti da bandi); programmi non profit di servizi tecnologici, Digital Europe e programmi europei trasversali. Non sono bandi aperti per definizione. 

## Riesame del 13 dicembre 2026

Tutte le 36 revisioni segnalate dal primo ricalcolo (13 aperte, 23 storiche) sono state riesaminate per cinque ambiti sulle evidenze già conservate; non è una nuova verifica integrale degli allegati. Il registro config/project_affinity_reviews.json associa la decisione a identità, fonte e snapshot esatto degli estratti e della revisione: se variano, il giudizio automatico torna applicabile. Ammissibilità e impedimenti restano invariati. Sono aggiunti otto programmi di monitoraggio: Fondo per la Repubblica Digitale, Digital Europe (due pagine), Horizon Cluster 2, Google, Microsoft, TechSoup, editoria Regione Piemonte. I programmi in natura sono monitorati ma non acquisiti come bandi monetari. Nessuna apertura, candidatura o valore economico presunto.

## Riesame del 13 dicembre 2026
Prima scansione: 313/313 schede valutate, 36 segnalate per riesame (13 aperte). Il registro config/project_affinity_reviews.json registra 36 valutazioni motivate sulla documentazione già estratta. Non costituisce nuova lettura integrale dei bandi. Le valutazioni sono vincolate a ID, fonte, URL e cinque campi di evidenza; variazioni riaprono il riesame. Affinità alta non cancella impedimenti di candidatura (es. AI economia sociale, editoria locale). Le misure estranee (protezione civile, agricoltura, cinema specialistico) sono distinte dai progetti realmente culturali. Aggiunti cinque programmi/finanziatori da fonti ufficiali: Google e Microsoft non profit come riferimenti per benefici in natura, EIT Culture & Creativity, Horizon Cluster 2 e Digital Europe come pagine da monitorare. Non sono automaticamente bandi aperti. Il requisito di ampliamento è incrementale; verificare la copertura effettiva dei connettori e non dichiarare supporto monetario per crediti o servizi.
