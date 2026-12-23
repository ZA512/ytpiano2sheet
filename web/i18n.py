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
    'Rechercher un morceau': 'Search songs',
    'Rechercher un morceau…': 'Search songs…',
    'Trier les morceaux': 'Sort songs',
    'Derniers ajouts': 'Recently added',
    'Titre A–Z': 'Title A–Z',
    'Mes morceaux testés': 'My most opened',
    'Les plus ouverts': 'Most opened by family',
    'Mes favoris': 'My favorites',
    'Titre': 'Title',
    'Ajouté par': 'Added by',
    'Ajouté par {owner}': 'Added by {owner}',
    'Mes ouvertures': 'My opens',
    'ouv.': 'opens',
    'Favori': 'Favorite',
    'Télécharger le MIDI': 'Download MIDI',
    'Jouer': 'Play',
    'Travailler ce morceau dans le lecteur local': 'Practice this song in the built-in player',
    'Piano interactif et notes descendantes': 'Interactive piano and falling notes',
    'Position dans le morceau': 'Song position',
    'Mode': 'Mode',
    'Écouter': 'Listen',
    'Attendre les deux mains': 'Wait for both hands',
    'Travailler la main gauche': 'Practice the left hand',
    'Travailler la main droite': 'Practice the right hand',
    'Vitesse': 'Speed',
    'Début A': 'Start A',
    'Fin B': 'End B',
    'Boucle A–B': 'A–B loop',
    'Clavier MIDI': 'MIDI keyboard',
    'Entrée MIDI': 'MIDI input',
    'Tu peux aussi jouer sur le piano à l’écran.': 'You can also play the on-screen piano.',
    'Ouvrir ce MIDI dans Symplethesia': 'Open this MIDI in Symplethesia',
    'Ouvrir ce MIDI dans Midiano': 'Open this MIDI in Midiano',
    'Ouvrir Midiano seul': 'Open Midiano on its own',
    'Télécharger le MIDI et ouvrir Midiano': 'Download MIDI and open Midiano',
    'Ouvrir Symplethesia seul': 'Open Symplethesia on its own',
    'Télécharger le MIDI et ouvrir Symplethesia': 'Download MIDI and open Symplethesia',
    'Télécharger le module Firefox': 'Download the Firefox extension',
    'Installer le module Firefox': 'Install the Firefox extension',
    'Si Midiano reste sur Song Library, télécharge le MIDI et ouvre-le avec File dans le lecteur.':
        'If Midiano stays on Song Library, download the MIDI and open it with File in the player.',
    'Avec le module Firefox déjà chargé, clique sur son icône dans cet onglet pour autoriser la bibliothèque. Le ZIP ci-dessous est déjà configuré pour cette adresse.':
        'If the Firefox extension is already loaded, click its toolbar icon in this tab to allow the library. The ZIP below is already configured for this address.',
    'Détails du morceau': 'Song details',
    'Détails du morceau avec avertissement d’octave': 'Song details with octave warning',
    'Partager le MIDI': 'Share MIDI',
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

# Browser-side actions and messages returned by the Firefox bridge.
ENGLISH_BROWSER = {
    'Chargement du MIDI…': 'Loading MIDI…',
    'Lecture': 'Play',
    'Pause': 'Pause',
    'Impossible de lire ce MIDI.': 'Could not read this MIDI file.',
    'Ce morceau ne contient aucune note jouable.': 'This song has no playable notes.',
    'Place B après A.': 'Place B after A.',
    'Joue {notes} pour continuer.': 'Play {notes} to continue.',
    'Clavier MIDI connecté.': 'MIDI keyboard connected.',
    'Aucune entrée MIDI détectée.': 'No MIDI input found.',
    'Le clavier MIDI demande un navigateur compatible et une adresse HTTPS.':
        'The MIDI keyboard requires a compatible browser and HTTPS.',
    'Impossible d’accéder aux entrées MIDI.': 'Could not access MIDI inputs.',
    'Bluetooth MIDI': 'Bluetooth MIDI',
    'Déconnecter Bluetooth': 'Disconnect Bluetooth',
    'Clavier Bluetooth déconnecté.': 'Bluetooth keyboard disconnected.',
    'Clavier Bluetooth connecté.': 'Bluetooth keyboard connected.',
    'Impossible de connecter le clavier Bluetooth MIDI.': 'Could not connect to the Bluetooth MIDI keyboard.',
    '{count} morceau': '{count} song',
    '{count} morceaux': '{count} songs',
    '{count} ouverture dans la famille': '{count} family open',
    '{count} ouvertures dans la famille': '{count} family opens',
    'Envoi en cours…': 'Uploading…',
    'Fichier indisponible.': 'File unavailable.',
    'Le MIDI n’a pas pu être lu.': 'Could not read the MIDI file.',
    'Symplethesia n’a pas confirmé l’ouverture.': 'Symplethesia did not confirm that the file opened.',
    'Symplethesia ne répond pas.': 'Symplethesia is not responding.',
    'Autorise l’ouverture d’un nouvel onglet et réessaie.': 'Allow the new tab to open and try again.',
    'Impossible de préparer le MIDI pour Midiano.': 'Could not prepare the MIDI for Midiano.',
    'En attente de la récupération du MIDI par Midiano…': 'Waiting for Midiano to fetch the MIDI…',
    'Midiano n’a pas récupéré le MIDI. Si le navigateur demande l’accès au réseau local, autorise-le. Tu peux aussi importer le fichier manuellement.':
        'Midiano has not fetched the MIDI. Allow local network access if your browser asks, or import the file manually.',
    'MIDI téléchargé. Dans Midiano, clique sur File pour l’ouvrir.':
        'MIDI downloaded. Click File in Midiano to open it.',
    'MIDI téléchargé. Dans Symplethesia, clique sur Open file pour l’importer.':
        'MIDI downloaded. Click Open file in Symplethesia to import it.',
    'Ouverture dans Symplethesia…': 'Opening in Symplethesia…',
    'Morceau ouvert. Appuie sur Lecture dans l’onglet Symplethesia.': 'Song opened. Press Play in the Symplethesia tab.',
    'Téléchargement impossible. Recharge la page et réessaie.': 'Download failed. Reload the page and try again.',
    'Impossible de modifier le favori.': 'Could not update the favorite.',
    'Le MIDI est prêt. Touche de nouveau Partager.': 'The MIDI is ready. Tap Share again.',
    'Le fichier est téléchargé. Tu peux l’ouvrir depuis tes fichiers.':
        'The file was downloaded. You can open it from your files.',
    'Impossible de préparer le partage.': 'Could not prepare the file for sharing.',
    'Le module Firefox est indisponible. Recharge la bibliothèque.': 'The Firefox extension is unavailable. Reload the library.',
    'Cette adresse n’est pas activée dans le module Firefox.': 'The Firefox extension is not enabled for this address.',
    'Le MIDI est invalide ou trop volumineux pour le module.': 'The MIDI file is invalid or too large for the extension.',
    'L’onglet Symplethesia a été fermé.': 'The Symplethesia tab was closed.',
    'Le lecteur n’a pas confirmé l’ouverture.': 'The player did not confirm that the file opened.',
    'L’onglet Symplethesia a changé de page.': 'The Symplethesia tab navigated away.',
    'Le fichier reçu n’est pas un MIDI valide.': 'The received file is not a valid MIDI file.',
    'Le bouton d’import de Symplethesia est introuvable.': 'Could not find the Symplethesia import button.',
    'Symplethesia a changé son sélecteur de fichiers.': 'The Symplethesia file picker has changed.',
    'L’assistant d’import n’a pas reçu le MIDI.': 'The import wizard did not receive the MIDI file.',
    'Le champ de titre est introuvable.': 'Could not find the title field.',
    'L’import de Symplethesia n’a pas abouti.': 'Symplethesia could not complete the import.',
    'L’analyse de Symplethesia n’est pas terminée.': 'Symplethesia has not finished analyzing the file.',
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
