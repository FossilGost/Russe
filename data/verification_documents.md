# Vérification des ajouts du 6 novembre 2026

94 nouvelles entrées ajoutées après les 164 entrées existantes : total 258.
Les anciennes entrées et leurs identifiants sont inchangés. Aucune modification
de la base de progression n'est nécessaire.

## Documents retenus

- `Devoirs_maison_3_Russe_Etre_Avoir.pdf` : exemples complets et corrigés non
  ambigus des exercices sur être, avoir et les possessifs. Les productions libres
  ne sont pas importées comme réponses uniques.
- `Russian_Verbs_Быть_и_Иметь_corrige.pdf` : six pages examinées visuellement et
  comparées au cours original `Russian Verbs - Быть и Иметь.pdf`. La version
  corrigée est la référence retenue ; aucun double import du cours original.
- `Притяжательные местоимения и род.pdf` : tableau au nominatif, formes
  manquantes et groupes nominaux. Les genres des noms russes sont respectés,
  même quand ils diffèrent du français.
- `fiche_pedagogique_lecon_2 1.pdf` : complément au vocabulaire déjà importé de
  la leçon 2 ; ajout de phrases et groupes de mots sans répéter les entrées
  existantes. L'opposition question/affirmation est expliquée dans le rappel,
  sans créer deux réponses ne différant que par la ponctuation ignorée par
  le correcteur.

## Corrections et précisions appliquées dans l'application

- Dans le cours original être/avoir, page 3, `Ты готовит?` est incorrect pour
  « Tu es prêt ? ». La version corrigée donne bien `Ты готов?` : c'est cette
  forme qui est retenue, avec indication du destinataire masculin. Le rappel
  mentionne aussi `Ты готова?` pour une femme.
- L'absence du verbe être est présentée comme le cas général dans les phrases
  simples au présent, et non une interdiction universelle de l'employer.
- `У меня есть…` est une construction de possession, non la conjugaison
  d'`иметь`. Les formes après `у` sont au génitif ; l'emploi d'`есть` dépend du
  contexte. On n'en déduit pas une traduction automatique de tout « avoir ».
- Les tableaux des possessifs sont explicitement limités au nominatif.
  `его`, `её`, `их` restent invariables en emploi possessif ; les traductions
  des groupes précisent le possesseur pour éviter l'ambiguïté de son/sa/ses.
- Le mémo du PDF sur le genre est trop général : les terminaisons sont des
  indices avec exceptions. `папа` est masculin ; le pluriel n'est pas limité
  à `-и`, comme le montre `дома` (« maisons »).
- Les accents toniques des entrées ont été ajoutés pour la lecture.
  `два до́ма` (« deux maisons ») se distingue de `до́ма` (« à la maison »)
  par son contexte, malgré une forme identique.
- L'intonation est décrite sur la syllabe accentuée du mot mis en relief.
  La voix synthétique n'est pas présentée comme une reproduction garantie
  des courbes pédagogiques.

## Exclusions

Le dossier personnel `Упражниние` n'est pas une source. Son document
`Texte_russe.docx`, ainsi que `Texte_russe.pdf` présent à la racine et contenant
le même dialogue personnel, ne sont pas intégrés. Le manuel Tome 1 et les
images non transcrites restent exclus du catalogue.

Les corrections portent sur le contenu intégré dans l'application ; les PDF
originaux du dossier Documents ne sont pas réécrits.

## Accès dans l'application

- Carnet « Mes mots » : section dépliable « Repères de cours ».
- Nouveaux thèmes : « Être au présent », « Avoir au présent »,
  « Phrases et intonation » ; enrichissement du thème « Les possessifs ».
- Toutes les nouvelles entrées utilisent les exercices, la lecture normale
  et lente, les favoris et les révisions existants.

Après régénération du catalogue, redémarrer le serveur Flask pour charger
les nouvelles entrées (arrêter puis relancer `demarrer.bat`).

## Complément demandé le 13 novembre 2026 : calendrier et nombres

- Ajout explicite de 7 jours de la semaine, 12 mois de l’année et 101 nombres cardinaux de 0 à 100. Les mois sont ceux de l’année.
- Source `calendar_numbers` : complément pédagogique Slovo demandé, distinct des fiches PDF. Les formes de base et les accents sont fournis pour l’apprentissage ; les formes déclinées des jours et des mois sont expliquées dans les nouveaux cours.
- « Пя́тница » (ID 121) et « март » (ID 61) existaient : ils sont regroupés dans les nouveaux thèmes, sans changer leur identifiant, leur mot ou leur source d’origine. Les 118 autres entrées sont ajoutées à la suite du catalogue, qui atteint 414 entrées.
- Les nombres composés s’écrivent en deux mots (21 : два́дцать оди́н). Repères particuliers : 40 со́рок, 70 се́мьдесят, 80 во́семьдесят, 90 девяно́сто. Les cours distinguent les cardinaux des ordinaux et les variantes de genre de 1 et 2.
- Trois cours et listes complètes avec écoute normale et lente. Tous les modes d’exercice, les favoris et les révisions réutilisent ces entrées. Repères visuels locaux : calendrier et dizaines/unités.
- Les cours des jours et des mois reprennent le vocabulaire de « Дни недели и месяцы.jpg », les activités de « Дни недели Где.jpg » et les exercices ciblés du « Рабочий лист дни, месяцы, БЫТЬ и ИМЕТЬ ». Le cours distingue les formes de base des formes employées avec в ou во. Il signale le déplacement d’accent dans в сре́ду et dans des formes comme в январе́. Les phrases sur l’anniversaire complètent ces fiches.

## Leçon 3 · Consonnes dures et molles

- Le cours adapte la fiche « Fiche pédagogique - Leçon 3 _ Consonnes dures et molles.pdf ». Il reprend le geste de la langue, les repères d’orthographe, le signe mou, les quatre paires de mots de la page 3 et un exemple d’intonation interrogative.
- Le tableau de la page 1 omet к. Cette consonne possède une forme dure et une forme molle, comme г et х. Le cours évite cette omission et précise que la règle de la lettre suivante vise les consonnes qui ont les deux formes. Certains emprunts conservent une consonne dure devant е. [Référence Gramota sur les consonnes dures et molles](https://gramota.ru/biblioteka/spravochniki/russkij-yazyk-kratkij-teoreticheskij-kurs-dlya-shkolnikov/tverdye-i-myagkie-soglasnye-zvuki)
- Les quatre paires audio de la fiche sont complétées par лук / люк, у́гол / у́голь, рука́ / ру́ки et les deux groupes de la page 3 Де́ти до́ма et Пя́ть пи́сем. Un exemple distingue le ь de бра́ть, qui indique un т mou, du ь de мышь, qui joue un rôle grammatical. [Référence Gramota sur les fonctions de ь](https://gramota.ru/biblioteka/spravochniki/russkij-yazyk-kratkij-teoreticheskij-kurs-dlya-shkolnikov/funkcii-i-pravopisanie-myagkogo-i-tverdogo-znakov)

## Mots interrogatifs · Вопросительные слова

- Les images « Вопросительные слова 2.jpg » et « Вопросительные слова 3.jpg » présentent les mêmes formes principales. La troisième ajoute les traductions françaises. La fiche « Вопросительные слова 4.jpg » présente aussi что, как et зачем. « Дни недели Где.jpg » fournit l’exemple Где мы бы́ли? — В понеде́льник — в шко́ле.
- Le cours explique la différence entre кака́я et каку́ю par la fonction de су́мка dans deux questions. Il écrit на чём avec ё pour guider la lecture et montre que во что peut se traduire par « à quoi » avec игра́ть, selon le contexte.
- Отку́да, les phrases d’application et l’exercice de révision complètent les fiches. Les images du dossier de sources restent intactes.

## Nouvel An · 16 décembre 2026

La page unique de « Новогодний_словарь_RU-FR.pdf » contient 16 entrées. Slovo conserve les paires singulier et pluriel et répartit les entrées 464 à 479 entre « Le sapin et les cadeaux » et « La neige et la fête ».

- Les dessins du PDF montrent des boules de Noël pour игру́шка et игру́шки. Le sens général est « jouet » ou « jouets ». Les fiches précisent le contexte du sapin et distinguent ёлочная игру́шка (décoration de sapin) et ёлочный шар (boule de Noël).
- Са́ни est un pluriel russe même lorsqu’on parle d’un seul traîneau. Le français conserve le singulier du document.
- Les exemples, les explications et les illustrations de Slovo complètent le lexique. Les dessins du PDF ne sont pas repris et le fichier source reste intact.
