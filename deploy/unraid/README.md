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

Crée un compte par personne. La commande te demande le mot de passe et écrit son hachage dans `.env`. Elle préserve les autres comptes et la clé de session lors des ajouts suivants.

La longueur minimale par défaut est de 12 caractères. Pour la modifier, ajoute par exemple `YTPIANO2SHEET_MIN_PASSWORD_LENGTH=6` à ton `.env` avant de lancer la commande de gestion. Les valeurs de 1 à 1024 sont acceptées. Le réglage s’applique à la création des comptes et aux changements de mot de passe.

```bash
docker run --rm -it --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/setup" \
  ghcr.io/za512/ytpiano2sheet:latest \
  python -m web.manage user matthieu --env-file /setup/.env

docker compose config --quiet
docker compose up -d --wait
```

Pour chaque compte suivant, répète la première commande avec son identifiant et applique la nouvelle configuration avec `docker compose up -d --wait web`. Conserve les apostrophes autour du JSON dans `.env`. Elles préservent les caractères `$` des hachages. [Syntaxe des fichiers .env dans Compose](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/#env-file-syntax)

Si tu génères la ligne des comptes dans un conteneur temporaire avant de la coller dans l’éditeur `.env` de Compose Manager, passe la même valeur à ce conteneur avec `-e YTPIANO2SHEET_MIN_PASSWORD_LENGTH=6` dans la commande `docker run`, avant le nom de l’image.

Ouvre ensuite `http://IP_DE_TON_UNRAID:8000` avec le port configuré dans `.env`. Si tu utilises le module Firefox, clique une fois sur son icône depuis la bibliothèque Unraid pour autoriser cette adresse.

## Mettre à jour après un push

Si ton installation suit encore `codex-family-midi`, remplace la ligne de l’image dans ton fichier `.env` par `YTPIANO2SHEET_IMAGE=ghcr.io/za512/ytpiano2sheet:latest`. Garde tes comptes et ton chemin `appdata` dans le même fichier.

Attends le passage au vert du workflow **Build and publish Docker image**, puis relance `docker compose up -d --wait` dans le dossier du stack. Compose tire l’image référencée dans `.env` et utilise le répertoire `appdata` pour les données persistantes. [Politique de récupération Compose](https://docs.docker.com/reference/compose-file/services/#pull_policy)
