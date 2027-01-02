"""French source strings and English translations for the family web interface."""

DEFAULT_LANGUAGE = 'fr'
SUPPORTED_LANGUAGES = {'fr', 'en'}

ENGLISH = {
    # Navigation and account
    'Piano en famille': 'Family Piano',
    'Navigation principale': 'Main navigation',
    'Bibliothèque': 'Library',
    'Convertir': 'Convert',
    'Déconnexion': 'Sign out',
    'Connexion': 'Sign in',
    'Première connexion': 'First sign-in',
    'Identifiant': 'Username',
    'Mot de passe': 'Password',
    'Choisir mon mot de passe': 'Set my password',
    'Confirmer le mot de passe': 'Confirm password',
    'Au moins {minimum} caractères.': 'At least {minimum} characters.',
    'Au moins un caractère.': 'At least one character.',
    'Utilise entre {minimum} et {maximum} caractères.': 'Use between {minimum} and {maximum} characters.',
    'Cet identifiant ne peut pas être configuré ici. Essaie de te connecter.':
        'This username cannot be set up here. Try signing in.',
    'Les mots de passe diffèrent.': 'The passwords do not match.',
    'Se connecter': 'Sign in',
    'Identifiant ou mot de passe incorrect.': 'Incorrect username or password.',
    'Trop de tentatives. Réessaie dans quelques minutes.': 'Too many attempts. Try again in a few minutes.',
    'Recharge la page avant de réessayer.': 'Reload the page and try again.',
    'Une erreur est survenue': 'Something went wrong',
    'Demande invalide.': 'Invalid request.',
    'Page introuvable.': 'Page not found.',
    'Adresse de bibliothèque invalide.': 'Invalid library address.',
    'Retour': 'Back',

    # Library
    'Morceaux MIDI': 'MIDI songs',
    'Catalogue': 'Catalog',
    'Replier ou déplier le catalogue': 'Collapse or expand the catalog',
    'Rechercher un morceau': 'Search songs',
    'Rechercher un morceau…': 'Search songs…',
    'Trier les morceaux': 'Sort songs',
    'Derniers ajouts': 'Recently added',
    'Titre A–Z': 'Title A–Z',
    'Mes morceaux testés': 'My most opened',
    'Les plus ouverts': 'Most opened by family',
    'Mes favoris': 'My favorites',
    'Titre': 'Title',
    'Niveau': 'Level',
    'Filtres': 'Filters',
    'Ton niveau': 'Your level',
    'Tous les niveaux': 'All levels',
    'Sans niveau': 'Unrated',
    'Facile': 'Easy',
    'Intermédiaire': 'Intermediate',
    'Avancé': 'Advanced',
    'Déduit du titre': 'Based on the title',
    'Automatique': 'Automatic',
    'Enregistrer': 'Save',
    'Choisis un niveau dans la liste.': 'Choose a level from the list.',
    'Rechercher un titre ou un membre…': 'Search by title or member…',
    'Ajouté par': 'Added by',
    'Ajouté par {owner}': 'Added by {owner}',
    'Mes ouvertures': 'My opens',
    'Ouvertures': 'Opens',
    'ouv.': 'opens',
    'Favori': 'Favorite',
    'Télécharger le MIDI': 'Download MIDI',
    'Jouer': 'Play',
    'Jouer dans le lecteur intégré': 'Play in the built-in player',
    'Piano interactif et notes descendantes': 'Interactive piano and falling notes',
    'Position dans le morceau': 'Song position',
    'Mode': 'Mode',
    'Écouter': 'Listen',
    'Attendre les deux mains': 'Wait for both hands',
    'Travailler la main gauche': 'Practice the left hand',
    'Travailler la main droite': 'Practice the right hand',
    'Vitesse': 'Speed',
    'Défilement': 'Lookahead',
    'Volume': 'Volume',
    'Métronome': 'Metronome',
    'BPM manuel': 'Manual BPM',
    'Nom des notes': 'Note labels',
    'Déplacer le repère A': 'Move marker A',
    'Déplacer le repère B': 'Move marker B',
    'Molette sur le curseur ou le piano : ±0,10 s. Avec Maj : ±0,01 s. Glisse les repères A et B pour ajuster la boucle.':
        'Wheel over the timeline or piano for ±0.10 s. Hold Shift for ±0.01 s. Drag markers A and B to adjust the loop.',
    'Début A': 'Start A',
    'Fin B': 'End B',
    'Boucle A–B': 'A–B loop',
    'Clavier MIDI': 'MIDI keyboard',
    'Entrées MIDI du système': 'System MIDI inputs',
    'À utiliser si le clavier ne figure pas dans les entrées MIDI du système.':
        'Use this if your keyboard is missing from the system MIDI inputs.',
    'Réglages du lecteur': 'Player settings',
    'Pistes': 'Tracks',
    'MG': 'LH',
    'MD': 'RH',
    'Entrée MIDI': 'MIDI input',
    'Tu peux aussi jouer sur le piano à l’écran.': 'You can also play the on-screen piano.',
    'Ouvrir ce MIDI dans Midiano': 'Open this MIDI in Midiano',
    'Ouvrir Symplethesia et télécharger le MIDI': 'Open Symplethesia and download the MIDI',
    'Détails du morceau': 'Song details',
    'Détails du morceau avec avertissement d’octave': 'Song details with octave warning',
    'Coupures recollées à l’image · {count}': 'False cuts joined using video · {count}',
    'Coupures recollées avec le son · {count}': 'False cuts joined using audio · {count}',
    'Attaques retrouvées avec le son · {count}': 'Attacks recovered using audio · {count}',
    'Contrôle audio indisponible · aucune bande-son exploitable': 'Audio check unavailable · no usable soundtrack',
    'Contrôle audio ignoré · alignement insuffisant': 'Audio check skipped · insufficient alignment',
    'Contrôle audio non déclenché · aucun groupe de répétitions à vérifier': 'Audio check skipped · no group of repeated notes to check',
    'Partager le MIDI': 'Share MIDI',
    'Supprimer': 'Delete',
    'Ce morceau sera retiré de la bibliothèque de toute la famille.': 'This song will be removed from the shared family library.',
    'Confirmer la suppression': 'Confirm deletion',
    'Morceau supprimé de la bibliothèque.': 'Song removed from the library.',
    'Attends la fin de la reconversion avant de supprimer ce morceau.': 'Wait for the new conversion to finish before deleting this song.',
    'Pistes et mains': 'Tracks and hands',
    'Piste {track}': 'Track {track}',
    'couleur indéterminée': 'unknown color',
    'Sans attribution': 'Unassigned',
    'Main gauche': 'Left hand',
    'Main droite': 'Right hand',
    'Enregistrer mes choix': 'Save my choices',
    'La bibliothèque est vide': 'The library is empty',
    'Convertis une première vidéo pour ajouter un morceau.': 'Convert a video to add your first song.',
    'Aucun morceau ne correspond à la recherche.': 'No songs match your search.',
    'Ce MIDI est introuvable.': 'This MIDI file could not be found.',
    'Choisis une main dans la liste.': 'Select a hand from the list.',
    'Tes choix de main ont été enregistrés.': 'Your hand assignments have been saved.',

    # Conversion
    'Convertir une vidéo': 'Convert a video',
    'Les MIDI générés rejoignent la bibliothèque familiale.': 'Converted MIDI files are added to the family library.',
    'Source de la vidéo': 'Video source',
    'Liens YouTube': 'YouTube links',
    'Refaire les MIDI déjà présents': 'Regenerate existing MIDI files',
    'Refaire le MIDI': 'Regenerate MIDI',
    'MIDI remplacé · version {revision}': 'MIDI replaced · version {revision}',
    'Ce MIDI est déjà dans la bibliothèque.': 'This MIDI is already in the library.',
    '{count} vidéos ont déjà un MIDI dans la bibliothèque.': '{count} videos already have a MIDI in the library.',
    'Cette vidéo est déjà dans la file de conversion.': 'This video is already in the conversion queue.',
    '{count} vidéos sont déjà dans la file de conversion.': '{count} videos are already in the conversion queue.',
    'Un lien par ligne, jusqu’à {limit} vidéos. Les réglages s’appliquent à toute la liste.':
        'One link per line, up to {limit} videos. These settings apply to the entire list.',
    'Fichier vidéo': 'Video file',
    'Vidéo depuis ton appareil': 'Video from your device',
    'Jusqu’à {size} Mio.': 'Up to {size} MiB.',
    'Clavier de sortie': 'Output keyboard',
    '{size} touches': '{size} keys',
    'Une piste par couleur': 'One track per color',
    'Réglages de calibration': 'Calibration settings',
    'Touche blanche la plus basse': 'Lowest white key',
    'Repère note et position': 'Reference note and position',
    'Bande du clavier': 'Keyboard band',
    'Si deux claviers sont visibles, indique la ligne où tombent les barres et le bas du clavier à lire, en pixels ou en pourcentage de la hauteur.':
        'If two keyboards are visible, enter the strike line and the bottom edge of the keyboard to read, in pixels or as percentages of the frame height.',
    'Créer le MIDI': 'Create MIDI',
    'Mes conversions': 'My conversions',
    'Tes conversions apparaîtront ici.': 'Your conversions will appear here.',
    'Voir dans la bibliothèque': 'View in library',
    'Choisis un lien YouTube ou un fichier vidéo.': 'Choose a YouTube link or a video file.',
    'Colle un lien vers une vidéo YouTube.': 'Paste a link to a YouTube video.',
    'Le lien YouTube à la ligne {line} est invalide.': 'The YouTube link on line {line} is invalid.',
    'Tu peux ajouter au maximum {limit} liens YouTube à la fois.': 'You can add up to {limit} YouTube links at a time.',
    'Choisis une taille de clavier dans la liste.': 'Select a keyboard size from the list.',
    'Indique une note valide pour la touche la plus basse, par exemple G1.': 'Enter a valid note for the lowest key, such as G1.',
    'Le repère doit avoir le format C4@404.': 'Use the format C4@404 for the reference note.',
    'Indique le haut et le bas du clavier, par exemple 222:450 ou 30.5%:62%.':
        'Enter the top and bottom of the keyboard, such as 222:450 or 30.5%:62%.',
    'Format vidéo non pris en charge.': 'Unsupported video format.',
    'Le fichier vidéo est vide.': 'The video file is empty.',
    'Fichier trop volumineux': 'File too large',
    'La limite est de {size} Mio par envoi.': 'The upload limit is {size} MiB.',
    'Vidéo ajoutée à la file de conversion.': 'Video added to the conversion queue.',
    '{count} vidéos ajoutées à la file de conversion.': '{count} videos added to the conversion queue.',
    'Vidéo YouTube · {source}': 'YouTube video · {source}',
    'Envoi du fichier': 'File upload',
    'Téléchargement': 'Download',
    'Ajout à la bibliothèque': 'Adding to library',
    'MIDI disponible': 'MIDI ready',
    'Prêt': 'Ready',
    'Paramètres MIDI': 'MIDI settings',
    'Échec': 'Failed',
    'En cours': 'In progress',
    'Non renseigné': 'Unknown',
    'En attente': 'Waiting',
    'En pause': 'Paused',
    'HTTP 403 · tentative {attempt} dans {delay}': 'HTTP 403 · attempt {attempt} in {delay}',
    'File YouTube en pause · reprise dans {delay}': 'YouTube queue paused · resumes in {delay}',
    'Réception de la vidéo': 'Receiving video',
    'Échantillonnage de la vidéo': 'Sampling video',
    'Calibration du clavier': 'Calibrating keyboard',
    'Mesure du défilement': 'Measuring scroll speed',
    'Lecture de la vidéo': 'Reading video',
    'Alignement des touches': 'Aligning keys',
    'Détection des barres': 'Detecting bars',
    'Association des barres aux touches': 'Matching bars to keys',
    'Assemblage des notes': 'Assembling notes',
    'Vérification des attaques': 'Checking note attacks',
    'Vérification avec la bande-son': 'Checking against the soundtrack',
    'Regroupement par couleur': 'Grouping notes by color',
    'Écriture du MIDI': 'Writing MIDI',
    '{size} Mio reçus': '{size} MiB received',
    '{count} images': '{count} frames',
    '{count} images traitées': '{count} frames processed',
    '{count} touches': '{count} keys',
    '{count} touches traitées': '{count} keys processed',
    '{percent} % · {text}': '{percent}% · {text}',

    # Stored worker messages
    'Le délai de traitement a été dépassé.': 'Processing timed out.',
    'YouTube demande une vérification ou une connexion. Utilise le formulaire d’envoi de vidéo.':
        'YouTube requires verification or sign-in. Use the video upload form.',
    'Le serveur vidéo limite temporairement les requêtes (HTTP 429). Utilise le formulaire d’envoi de vidéo.':
        'The video server is temporarily limiting requests (HTTP 429). Use the video upload form.',
    'Le serveur vidéo a refusé la requête (HTTP 403). La page YouTube peut rester visible dans ton navigateur.':
        'The video server rejected the request (HTTP 403). The YouTube page may still open in your browser.',
    'YouTube ne fournit aucun flux vidéo utilisable par le service pour ce lien.':
        'YouTube did not provide a usable video stream for this link.',
    'YouTube indique que la vidéo est privée ou indisponible pour le service.':
        'YouTube reports that the video is private or unavailable.',
    'La vidéo dépasse la limite de téléchargement de 512 Mio.': 'The video exceeds the 512 MiB download limit.',
    'yt-dlp a terminé sans fournir un fichier vidéo exploitable.': 'yt-dlp finished without producing a usable video file.',
    'Téléchargement YouTube impossible.': 'Could not download the YouTube video.',
    'Identifiant YouTube invalide.': 'Invalid YouTube video ID.',
    'Le fichier vidéo envoyé est introuvable.': 'The uploaded video file could not be found.',
    'Calibration du clavier\u00a0: ': 'Keyboard calibration: ',
    'Aucun MIDI généré. Vérifie que le clavier et les barres sont visibles.':
        'No MIDI was generated. Check that the keyboard and falling bars are visible.',
    'Octave estimée. Vérifie le registre dans le MIDI.': 'The octave was estimated. Check the register in the MIDI file.',
    'Erreur interne pendant le traitement de la vidéo.': 'An internal error occurred while processing the video.',
}

# Browser-side actions and messages.
ENGLISH_BROWSER = {
    'Version MIDI {revision}': 'MIDI version {revision}',
    'Tempo à la vitesse de lecture': 'Tempo at playback speed',
    'Tempo par défaut': 'Default tempo',
    'Mesure par défaut': 'Default time signature',
    'Mesure {number}': 'Bar {number}',
    'Clic du métronome indisponible.': 'The metronome click could not be loaded.',
    'Chargement du MIDI…': 'Loading MIDI…',
    'Lecture': 'Play',
    'Pause': 'Pause',
    'Impossible de lire ce MIDI.': 'Could not read this MIDI file.',
    'Ce morceau ne contient aucune note jouable.': 'This song has no playable notes.',
    'Place B après A.': 'Place B after A.',
    'Sauvegarde de la boucle en attente.': 'Loop save pending.',
    'Joue {notes} pour continuer.': 'Play {notes} to continue.',
    'Choisir l’entrée MIDI': 'Choose a MIDI input',
    'Entrée MIDI active : {name}': 'Active MIDI input: {name}',
    'Entrée MIDI en attente : {name}': 'Waiting for MIDI input: {name}',
    'Impossible d’ouvrir l’entrée MIDI : {name}': 'Could not open MIDI input: {name}',
    'Ouverture de l’entrée MIDI…': 'Opening the MIDI input…',
    'Choisis l’entrée de ton clavier et joue une note pour la tester.': 'Select your keyboard input and play a note to test it.',
    'Dernière note : {note}': 'Last note: {note}',
    'Aucune entrée MIDI détectée.': 'No MIDI input found.',
    'Le clavier MIDI demande un navigateur compatible et une adresse HTTPS.':
        'The MIDI keyboard requires a compatible browser and HTTPS.',
    'Impossible d’accéder aux entrées MIDI.': 'Could not access MIDI inputs.',
    'Bluetooth direct': 'Direct Bluetooth',
    'Connexion Bluetooth…': 'Connecting over Bluetooth…',
    'Reconnexion Bluetooth en cours…': 'Reconnecting over Bluetooth…',
    'Impossible de reconnecter le clavier Bluetooth MIDI.': 'Could not reconnect the Bluetooth MIDI keyboard.',
    'Réessayer Bluetooth': 'Retry Bluetooth',
    'Bluetooth direct : {name}': 'Direct Bluetooth: {name}',
    'Déconnecter Bluetooth': 'Disconnect Bluetooth',
    'Clavier Bluetooth déconnecté.': 'Bluetooth keyboard disconnected.',
    'Impossible de connecter le clavier Bluetooth MIDI.': 'Could not connect to the Bluetooth MIDI keyboard.',
    '{count} morceau': '{count} song',
    '{count} morceaux': '{count} songs',
    '{count} ouverture dans la famille': '{count} family open',
    '{count} ouvertures dans la famille': '{count} family opens',
    'Envoi en cours…': 'Uploading…',
    'Fichier indisponible.': 'File unavailable.',
    'Autorise l’ouverture d’un nouvel onglet et réessaie.': 'Allow the new tab to open and try again.',
    'Impossible de préparer le MIDI pour Midiano.': 'Could not prepare the MIDI for Midiano.',
    'Téléchargement impossible. Recharge la page et réessaie.': 'Download failed. Reload the page and try again.',
    'Impossible de modifier le favori.': 'Could not update the favorite.',
    'Le MIDI est prêt. Touche de nouveau Partager.': 'The MIDI is ready. Tap Share again.',
    'Le fichier est téléchargé. Tu peux l’ouvrir depuis tes fichiers.':
        'The file was downloaded. You can open it from your files.',
    'Impossible de préparer le partage.': 'Could not prepare the file for sharing.',
}


def preferred_language(accept_languages):
    for tag, quality in accept_languages:
        language = tag.lower().split('-', 1)[0]
        if quality > 0 and language in SUPPORTED_LANGUAGES:
            return language
    return DEFAULT_LANGUAGE


def translate(message, language, **values):
    if language == 'en':
        message = ENGLISH.get(message, ENGLISH_BROWSER.get(message, message))
    return message.format(**values) if values else message


def browser_messages(language):
    return ENGLISH_BROWSER if language == 'en' else {}


def translate_job_message(message, language):
    """Translate persisted worker messages, including those from older versions."""
    if not message or language == DEFAULT_LANGUAGE:
        return message
    download = 'Téléchargement YouTube impossible.'
    if message.startswith(download + ' '):
        return translate(download, language) + message[len(download):].replace('[adresse masquée]', '[address hidden]')
    calibration = 'Calibration du clavier\u00a0: '
    if message.startswith(calibration):
        return translate(calibration, language) + message[len(calibration):]
    return translate(message, language)
