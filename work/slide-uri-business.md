# Slide-uri business DevOps #1 (limbaj de client, nu tehnic)

## Slide 1 – Luni dimineața, prețul corect în fiecare magazin
- Azi: 1,6% din magazine introduc prețurile manual după eșecul de duminică;
  un preț greșit rămâne activ o săptămână întreagă.
- Cu platforma: fiecare fișier de preț e verificat înainte să plece;
  prețul greșit e oprit, nu corectat după ce ajunge pe raft.

## Slide 2 – Zero pliante ilegale
- Exemplul Săptămâna grecească: reducere anunțată −29%, dar prețul
  anterior legal era deja prețul de ofertă. Risc de amendă și de încredere.
- Verificarea automată împotriva prețului anterior pe 30 de zile
  oprește pliantul înainte de tipărire și distribuire.

## Slide 3 – Control și revenire în minute
- Știm exact ce magazin a primit și a confirmat ce versiune de prețuri,
  pe calendarul fiecărei țări, inclusiv sărbători.
- Dacă o versiune e greșită, revenim la cea anterioară pentru un produs,
  un magazin sau o țară, fără să reactivăm promoții expirate.

## Răspunsuri pregătite
- Ce verificare ar fi oprit pliantul Ioanei Diaconu? Compararea reducerii
  anunțate cu prețul anterior pe 30 de zile calculat de analistul #4:
  24,99 ofertă versus 24,99 preț anterior înseamnă reducere zero, nu −29%.
- Cum respectă distribuirea calendarele UK și Belgia? Trimiterea e
  separată de activare: fișierul pleacă o dată, activarea urmează
  calendarul național local, Belgia luni/miercuri/vineri pe categorii,
  UK joi și duminică, cu sărbătorile luate în calcul per magazin.

## Script demo 3-5 minute
1. (30s) Problema: preț greșit luni, introducere manuală, fără rollback.
2. (60s) Rulăm generate: 720 de fișiere, 3 blocate, arătăm prețul de
   zece ori prea mare și cazul din pliant oprite.
3. (30s) Verify: fișierul modificat e respins.
4. (60s) Distribute: grup pilot 10 pe țară, jurnalul release_log.csv,
   3 confirmări lipsă pe retry selectiv.
5. (30s) Rollback la versiunea anterioară.
6. (30s) Concluzie: fiecare fișier ajuns în magazin a trecut verificările.
