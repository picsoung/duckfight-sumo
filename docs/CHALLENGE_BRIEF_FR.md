# DuckFightClub — fiche équipes

**Physical AI Builders Day · Paris · 1er décembre 2026**

Faites combattre deux Microducks dans une arène MuJoCo. Votre équipe prépare
une stratégie autonome et fournit une policy ; les organisateurs jouent les
matchs. Aucun robot physique ni GPU n'est nécessaire pour commencer.

## Pour démarrer

Le [guide équipes](HACKATHON.md) contient les commandes à copier, un premier
combattant prêt à l'emploi, un exercice d'optimisation sur CPU et les étapes de
dépôt. Le [kit v0.2.0](https://github.com/picsoung/duckfight-sumo/releases/tag/v0.2.0)
inclut les modèles du robot, deux policies de marche, l'arène locale et les
exemples. Installez les dépendances avant d'arriver ; aucun téléchargement de
modèle supplémentaire n'est nécessaire.

## Le principe des combats

- Une sortie est décidée lorsque le **centre du tronc** reste strictement
  au-delà de la limite jaune pendant **100 ms sans interruption**. Le tablier
  rose est hors limites. Une patte ou le bec seul ne suffit pas.
- Tomber est autorisé. Un retour dans le cercle remet le compteur de sortie à
  zéro.
- Une limite de temps atteinte ou deux sorties simultanées donnent un nul.
- Dans le mode premier à deux victoires, les côtés alternent à chaque manche,
  nuls compris. Après cinq manches sans deux victoires, le match est nul.
- Une erreur de policy fait perdre la manche ; une erreur numérique du
  simulateur annule le match.

Le kit explique le simulateur. Le rayon, les durées, le format du tournoi,
la procédure de départage et l'heure limite de dépôt seront confirmés dans le
[competition desk](https://duckfight.club/club/). Les exemples de l'atelier
utilisent un rayon de 0,5 m et des manches de 30 secondes pour s'entraîner.

## Ce que vous pouvez modifier

Commencez avec `examples/baselines/rookie-starter.onnx`. Il contient déjà une
policy de marche préentraînée et un contrôleur de combat simple. Modifiez la
vitesse, les virages et le retour vers le centre dans `examples/make_fighter.py`,
ou lancez la [recherche de paramètres sur CPU](../training/CPU_TUTORIAL.md).

Cet exercice garde le réseau de marche figé. Il optimise cinq paramètres de
stratégie ; il ne fait pas de fine-tuning neuronal ni de PPO. Mesurez les
résultats sur des graines et adversaires distincts : finir un entraînement ne
garantit pas de battre le combattant de départ.

## À fournir

Un fichier **ONNX autonome de 32 MiB maximum**, compatible CPU. Pour l'exercice
débutant : une entrée float32 `[1,72]`, une sortie `[1,14]` et le contrat
`sumo_v1`. Le réseau de marche et sa normalisation doivent être inclus dans le
fichier. Aucun package Python ou service externe n'est appelé pendant le match.

Ajoutez une courte description de votre stratégie et vos résultats de test au
dossier de projet du hackathon. La [liste de vérification du dépôt](SUBMISSION.md) explique
la différence entre le dépôt de policy et celui du projet.
