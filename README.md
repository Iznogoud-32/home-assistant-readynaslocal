# ReadyNAS Local 2.0.0 (fork)

Fork de [jasonwragg/home-assistant-readynaslocal](https://github.com/jasonwragg/home-assistant-readynaslocal) 1.3.1
(licence MIT annoncée par le README d'origine). Même domaine `readynaslocal` : la configuration et les
identifiants d'entités existants sont conservés. Rejoué avec un ReadyNAS 202 simulé (OS 6.10.10).

## Installation
1. Sauvegarder Home Assistant.
2. Dans HACS, retirer « ReadyNAS Local » (sinon une mise à jour écraserait le fork). Ne pas supprimer l'intégration dans « Appareils et services ».
3. Copier `custom_components/readynaslocal` dans `/config/custom_components/` (remplacer le dossier entier).
4. Redémarrer Home Assistant.

Retour arrière : réinstaller la version d'origine avec HACS et redémarrer.

## Changements
- Un seul coordinateur : 6 requêtes par cycle de 30 s.
- Capteurs par disque : erreurs ATA, température, série, firmware, vitesse, baie, volume.
- Alerte « ATA Errors Increasing » : active si le compteur a augmenté sur les 30 derniers jours.
  La référence est le compteur lu à la première mise en route. L'attribut `above_netgear_threshold` passe à vrai au-delà de +10.
- Pourcentage utilisé corrigé. Tailles en GiB (valeurs inchangées, unité désormais exacte).
- Santé et espace faible évalués sur tous les volumes.
- Nouveaux indicateurs système et volume. Le sens des indicateurs « Firmware Update/Reset Flag » reste à confirmer.
- Vérification du certificat TLS : réellement appliquée si `verify_ssl` est choisi à la configuration.

## Crédits
Intégration d'origine par [Jason Wragg](https://github.com/jasonwragg/home-assistant-readynaslocal).
Ce fork n'est ni affilié à NETGEAR ni approuvé par lui.
