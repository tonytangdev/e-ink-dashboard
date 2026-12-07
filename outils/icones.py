"""Génère les icônes PNG de la PWA dans static/ :  python outils/icones.py"""
import os
from PIL import Image, ImageDraw

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static")
NOIR, BLANC = (17, 17, 17, 255), (255, 255, 255, 255)


def dessin(taille=1024, echelle=1.0, arrondi=True):
    """Fond noir + page blanche avec deux cases cochées. `echelle` < 1 pour la zone sûre (maskable)."""
    img = Image.new("RGBA", (taille, taille), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if arrondi:
        d.rounded_rectangle([0, 0, taille - 1, taille - 1], radius=int(taille * .22), fill=NOIR)
    else:
        d.rectangle([0, 0, taille, taille], fill=NOIR)
    c = taille / 2
    s = lambda v: c + (v - 512) * echelle * taille / 1024  # coordonnées dessinées pour 1024
    d.rounded_rectangle([s(272), s(192), s(752), s(832)], radius=int(56 * echelle * taille / 1024), fill=BLANC)
    w = int(52 * echelle * taille / 1024)
    for y in (392, 600):
        d.line([(s(368), s(y)), (s(424), s(y + 56)), (s(536), s(y - 56))], fill=NOIR, width=w, joint="curve")
        for x, yy in ((368, y), (424, y + 56), (536, y - 56)):
            d.ellipse([s(x) - w / 2, s(yy) - w / 2, s(x) + w / 2, s(yy) + w / 2], fill=NOIR)
        d.line([(s(592), s(y + 16)), (s(672), s(y + 16))], fill=NOIR, width=w)
        for x in (592, 672):
            d.ellipse([s(x) - w / 2, s(y + 16) - w / 2, s(x) + w / 2, s(y + 16) + w / 2], fill=NOIR)
    return img


def sauver(img, nom, taille):
    img.resize((taille, taille), Image.LANCZOS).save(os.path.join(DOSSIER, nom), optimize=True)


if __name__ == "__main__":
    os.makedirs(DOSSIER, exist_ok=True)
    normal = dessin()
    sauver(normal, "icone-192.png", 192)
    sauver(normal, "icone-512.png", 512)
    sauver(normal, "favicon-32.png", 32)
    masquable = dessin(echelle=.78, arrondi=False)  # contenu dans la zone sûre (80 %)
    sauver(masquable, "icone-maskable-512.png", 512)
    apple = dessin(arrondi=False)  # iOS arrondit lui-même
    sauver(apple.convert("RGB"), "apple-touch-icon.png", 180)
    print("Icônes écrites dans", os.path.normpath(DOSSIER))
