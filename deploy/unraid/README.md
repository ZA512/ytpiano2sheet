# Déployer Piano en famille sur Unraid

GitHub Actions construit et teste une image Linux amd64, puis la publie dans GitHub Container Registry (GHCR). Unraid utilise cette image pour le serveur web et le service de conversion.

| Push GitHub | Image GHCR |
|---|---|
| `codex/family-midi` | `ghcr.io/za512/ytpiano2sheet:codex-family-midi` |
| `main` | `ghcr.io/za512/ytpiano2sheet:latest` |
| Tag `v…` | Le même tag sur GHCR |
| Chaque build | `sha-` suivi du SHA complet du commit |

Le fichier `.env.example` utilise `latest` pour suivre `main`. Pour installer un build précis, indique son tag dans `YTPIANO2SHEET_IMAGE`.

## Première installation

Dans le terminal Unraid, prépare deux répertoires sur le pool de ton choix. L’exemple utilise le pool `cache`. Le premier reçoit Compose et `.env`. Le second reçoit la base SQLite, les MIDI et le cache vidéo. Les identifiants 99 et 100 correspondent à `APP_UID` et `APP_GID` dans le fichier d’exemple. [Données Docker sur Unraid](https://docs.unraid.net/unraid-os/troubleshooting/common-issues/docker-troubleshooting/)

```bash
install -d -m 0700 /mnt/cache/appdata/ytpiano2sheet-stack
install -d -m 0750 -o 99 -g 100 /mnt/cache/appdata/ytpiano2sheet
cd /mnt/cache/appdata/ytpiano2sheet-stack

base=https://raw.githubusercontent.com/ZA512/ytpiano2sheet/refs/heads/main/deploy/unraid
curl -fsSL "$base/compose.yaml" -o compose.yaml
curl -fsSL "$base/.env.example" -o .env.example
cp -n .env.example .env
chmod 600 .env
```

Ajuste `YTPIANO2SHEET_DATA_DIR` si ton pool a un autre nom. SQLite utilise un répertoire local au serveur. `YTPIANO2SHEET_BIND` et `YTPIANO2SHEET_PORT` règlent l’accès depuis le réseau. Mets `YTPIANO2SHEET_HTTPS=1` si un proxy HTTPS expose l’application. [SQLite WAL](https://www.sqlite.org/wal.html)

### Accès à GHCR

Un premier paquet GHCR est créé en privé. Pour le tirer depuis Unraid, connecte Docker à GHCR avec ton identifiant GitHub et un jeton **classic** doté de `read:packages`. Exécute ces commandes dans le terminal Unraid et saisis le jeton à l’invite. [Authentification GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

```bash
read -rsp 'Jeton GHCR : ' PIANO_GHCR_TOKEN
printf '\n'
printf '%s' "$PIANO_GHCR_TOKEN" | docker login ghcr.io -u ZA512 --password-stdin
unset PIANO_GHCR_TOKEN
```

### Comptes et démarrage

Dans `.env`, indique les identifiants de ta famille, séparés par des virgules. Le minimum est de 12 caractères par défaut. Tu peux choisir une autre valeur entre 1 et 1024.

```dotenv
YTPIANO2SHEET_LOGINS=matthieu,alice,bob
YTPIANO2SHEET_MIN_PASSWORD_LENGTH=12
```

Dans **Compose Manager**, colle ces réglages dans **Edit Stack → ENV File**, puis lance **Compose Up**. Si ton stack utilise encore l'ancien fichier Compose qui exige `YTPIANO2SHEET_AUTH_JSON`, remplace son contenu dans **Edit Stack → Compose File** par le [Compose Unraid à jour](compose.yaml). Pour une installation depuis le terminal, lance `docker compose up -d --wait`.

Ouvre ensuite `http://IP_DE_TON_UNRAID:8000`. Chaque membre clique sur **Première connexion**, saisit son identifiant et choisit son mot de passe. Pendant cette étape, la première personne qui choisit un mot de passe pour un identifiant le revendique. Une fois enregistré, le mot de passe est haché dans la base SQLite du dossier `appdata`. Garde ce dossier quand tu recrées les conteneurs. Retirer un identifiant de `YTPIANO2SHEET_LOGINS` désactive son accès web au prochain redémarrage du service, sauf s'il figure aussi dans les anciens comptes JSON.

Si `YTPIANO2SHEET_AUTH_JSON` contient déjà des comptes, conserve sa valeur pour garder leurs mots de passe. Pour une nouvelle installation, laisse cette variable vide.

Pour ouvrir un MIDI dans Symplethesia sur Firefox ou Zen, télécharge le module depuis le bouton **Symplethesia** de la bibliothèque. Le ZIP contient déjà ton adresse Unraid. Charge-le via `about:debugging#/runtime/this-firefox`, puis recharge la bibliothèque. Si tu utilises le module générique du dépôt, clique sur son icône dans l’onglet de la bibliothèque pour autoriser cette adresse.

## Sauvegardes et récupération de la bibliothèque

Le service de conversion sauvegarde la base SQLite une fois par jour (UTC) dans le sous-dossier `backups/` de `YTPIANO2SHEET_DATA_DIR`. Les fichiers s’appellent `library-AAAA-MM-JJ.sqlite3`. Il conserve les sept derniers jours et la sauvegarde la plus récente de chacun des six derniers mois calendaires. Un fichier qui remplit les deux critères est conservé en un seul exemplaire.

Si tu as encore les fichiers dans le sous-dossier `midi/` du répertoire de données, tu peux reconstruire le catalogue depuis le terminal d’Unraid. Pour un stack nommé `piano`, utilise cette commande.

```bash
docker exec piano-worker-1 python -m web.manage rebuild-library
```

La commande ajoute les MIDI manquants sous le propriétaire `import`. Elle laisse les fichiers en place et ignore les MIDI déjà référencés ou identiques à un MIDI de la bibliothèque.

Garde les fichiers `<fichier>.mid.song.json` à côté des MIDI. Ils contiennent les titres affichables et les liens des conversions YouTube. Le worker les crée aussi au démarrage pour les anciens morceaux encore référencés dans la base. La reconstruction les utilise pour retrouver les titres et reconnaître les liens déjà convertis. Pour les fichiers sans ce JSON, elle utilise le nom du fichier. Les comptes et favoris se récupèrent depuis une sauvegarde SQLite.

## Mettre à jour après un push

Si ton installation suit encore `codex-family-midi`, remplace la ligne de l’image dans ton fichier `.env` par `YTPIANO2SHEET_IMAGE=ghcr.io/za512/ytpiano2sheet:latest`. Garde tes comptes et ton chemin `appdata` dans le même fichier.

Attends le passage au vert du workflow **Build and publish Docker image**, puis relance `docker compose up -d --wait` dans le dossier du stack. Compose tire l’image référencée dans `.env` et utilise le répertoire `appdata` pour les données persistantes. [Politique de récupération Compose](https://docs.docker.com/reference/compose-file/services/#pull_policy)
