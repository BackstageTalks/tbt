# SETY a GEMY: skúška celej cesty a poplach (#2205)

Od 15. do 20. 12. malo súkromné meranie kandidátov, ale neuložilo nič a ranná
kontrola to len vypísala. Od 21. 12. sú v ponuke iba zápasy ITF, ktoré výber
vynecháva, takže oprava #2611 sa naostro ešte nedala overiť.

- `test_sg_end_to_end.py`: jeden simulovaný zápas mimo ITF prejde skutočným výberom,
  slovenským kurzom, odovzdaním, zmrazením, uložením aj ranným počítadlom.
  Nahradená je len sieť a súbor modelu.
- `health_morning.py`: hlási, ak včera boli kandidáti a neuložilo sa nič. Mlčí pri
  0 kandidátoch, pri chýbajúcom kurze a pri zápasoch, ktoré už začali.

Bez zmeny modelu, výberu, ponuky, CDB a cronov. Žiadne platené volania. Kontrola
navyše prečíta logy včerajších behov predikcií z GitHubu.
Riziko: poplach navyše. Produkčné zachytenie ostáva neoverené. Návrat: revert.
