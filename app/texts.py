"""Finding texts: title, what it means, what to do. One place for web, CSV and mail."""
from datetime import date
SRC = 'https://support.google.com/merchants/answer/6324350'
DEADLINE = date(2027, 1, 31)
T = {
'en': {
 'size_small': ('Image too small: {w} × {h} px', 'Google requires at least 500 × 500 px for all products from 31 January 2027.', 'Upload a larger original. 1500 × 1500 px or more is what Google recommends. Do not just upscale a small file.'),
 'size_ok': ('Size is fine: {w} × {h} px', 'Meets the 500 × 500 px minimum.', ''),
 'single_colour': ('The image is one flat colour', 'Google does not accept a plain colour square as a product image, apart from a few paint categories.', 'Replace it with a photo of the product, unless the item is a paint shade that Google allows as a colour square.'),
 'border': ('Border around the image', 'Google asks for images without a border.', 'Crop the frame off and export the image again.'),
 'overlay_ok': ('No added text, badge or watermark', '', ''),
 'overlay.promo_text': ('Promotional text on the image', 'Google does not allow promotional text such as prices, discounts or shipping claims on the main image.', 'Use the clean original photo. Put the offer into sale_price, shipping or a promotion in Merchant Center.'),
 'overlay.watermark': ('Watermark on the image', 'Google does not allow watermarks or copyright marks over the product.', 'Replace it with the version without a watermark from your photographer or supplier.'),
 'overlay.badge_logo': ('Badge, seal or logo added to the image', 'Logos are only allowed when they are physically part of the product.', 'Remove the badge and move it to the product page or an additional text field.'),
 'shot_ok': ('Product fully visible', '', ''),
 'cropped': ('Product looks cut off', 'Shoppers and Google should see the complete product in the main image.', 'Use a photo with some space around the product. Google asks for 75 to 90 % of the frame.'),
 'placeholder': ('Placeholder instead of a product photo', 'Google does not accept placeholder or generic images.', 'Add a real product photo or leave the item out of the feed until you have one.'),
 'collage': ('Several photos in one image', 'The main image should show one clear view of the item.', 'Use a single photo as image_link and send the others as additional_image_link.'),
 'title_ok': ('Image matches the title', '', ''),
 'title_variant': ('Colour or variant differs from the title', 'Each variant needs its own image.', 'Link the photo of exactly this variant, or correct the title.'),
 'title_different': ('Image shows a different product', 'The title and the photo do not describe the same item.', 'Check the image_link of this item. Shifted rows in an export are a common cause.'),
 'fill_low': ('Product fills only about {fill} % of the frame', 'Google asks for 75 to 90 %.', 'Crop the empty space around the product.'),
 'fill_ok': ('Product fills about {fill} % of the frame', 'Inside the 75 to 90 % Google asks for.', ''),
 'fetch': ('Image could not be loaded', 'If we cannot load the image, Google may not be able to either.', 'Open the image URL in a private window and check for a wrong address, a login or a blocked crawler.'),
 'format': ('File format not supported', 'Google accepts JPEG, PNG, WebP, GIF, BMP and TIFF.', 'Export the image as JPEG, PNG or WebP.'),
 'file_big': ('File too large', 'The limit is 16 MB and 64 megapixels.', 'Export a smaller version, for example 2000 × 2000 px.')},
'de': {
 'size_small': ('Bild zu klein: {w} × {h} px', 'Google verlangt ab 31. Januar 2027 für alle Produkte mindestens 500 × 500 px.', 'Laden Sie ein größeres Original hoch. Google empfiehlt 1500 × 1500 px oder mehr. Kleine Dateien nicht einfach hochrechnen.'),
 'size_ok': ('Größe passt: {w} × {h} px', 'Erfüllt das Minimum von 500 × 500 px.', ''),
 'single_colour': ('Das Bild ist eine einzige Farbfläche', 'Google akzeptiert reine Farbflächen nicht als Produktbild, außer in wenigen Farben-Kategorien.', 'Ersetzen Sie es durch ein Foto des Produkts, falls der Artikel nicht zu diesen Farben-Kategorien gehört.'),
 'border': ('Rahmen um das Bild', 'Google möchte Bilder ohne Rahmen.', 'Schneiden Sie den Rahmen ab und exportieren Sie das Bild neu.'),
 'overlay_ok': ('Kein eingefügter Text, kein Siegel, kein Wasserzeichen', '', ''),
 'overlay.promo_text': ('Werbetext im Bild', 'Google erlaubt im Hauptbild keine Werbetexte wie Preise, Rabatte oder Versandangaben.', 'Verwenden Sie das saubere Originalfoto. Das Angebot gehört in sale_price, shipping oder eine Promotion im Merchant Center.'),
 'overlay.watermark': ('Wasserzeichen im Bild', 'Google erlaubt keine Wasserzeichen oder Copyright-Vermerke über dem Produkt.', 'Fordern Sie die Version ohne Wasserzeichen bei Fotograf oder Lieferant an.'),
 'overlay.badge_logo': ('Siegel, Badge oder Logo eingefügt', 'Logos sind nur erlaubt, wenn sie physisch zum Produkt gehören.', 'Entfernen Sie das Element und zeigen Sie es stattdessen auf der Produktseite.'),
 'shot_ok': ('Produkt vollständig sichtbar', '', ''),
 'cropped': ('Produkt wirkt abgeschnitten', 'Das Hauptbild sollte das ganze Produkt zeigen.', 'Verwenden Sie ein Foto mit etwas Rand. Google wünscht 75 bis 90 % der Bildfläche.'),
 'placeholder': ('Platzhalter statt Produktfoto', 'Google akzeptiert keine Platzhalter oder generischen Bilder.', 'Ergänzen Sie ein echtes Foto oder nehmen Sie den Artikel so lange aus dem Feed.'),
 'collage': ('Mehrere Fotos in einem Bild', 'Das Hauptbild sollte eine klare Ansicht des Artikels zeigen.', 'Ein einzelnes Foto als image_link verwenden, die übrigen als additional_image_link senden.'),
 'title_ok': ('Bild passt zum Titel', '', ''),
 'title_variant': ('Farbe oder Variante weicht vom Titel ab', 'Jede Variante braucht ihr eigenes Bild.', 'Verknüpfen Sie das Foto genau dieser Variante oder korrigieren Sie den Titel.'),
 'title_different': ('Bild zeigt ein anderes Produkt', 'Titel und Foto beschreiben nicht denselben Artikel.', 'Prüfen Sie den image_link dieses Artikels. Häufige Ursache: verrutschte Zeilen im Export.'),
 'fill_low': ('Produkt füllt nur etwa {fill} % des Bildes', 'Google wünscht 75 bis 90 %.', 'Schneiden Sie den leeren Rand um das Produkt ab.'),
 'fill_ok': ('Produkt füllt etwa {fill} % des Bildes', 'Im Bereich von 75 bis 90 %, den Google wünscht.', ''),
 'fetch': ('Bild konnte nicht geladen werden', 'Wenn wir das Bild nicht laden können, kann Google es womöglich auch nicht.', 'Öffnen Sie die Bild-URL in einem privaten Fenster und prüfen Sie Adresse, Login und Crawler-Sperren.'),
 'format': ('Dateiformat nicht unterstützt', 'Google akzeptiert JPEG, PNG, WebP, GIF, BMP und TIFF.', 'Exportieren Sie das Bild als JPEG, PNG oder WebP.'),
 'file_big': ('Datei zu groß', 'Erlaubt sind 16 MB und 64 Megapixel.', 'Exportieren Sie eine kleinere Version, zum Beispiel 2000 × 2000 px.')}}

def finding(lang, f):
    k = f['id']
    if k == 'overlay': k = 'overlay.' + f['kind']
    elif k in ('fetch_file_too_large', 'fetch_too_large', 'fetch_too_many_pixels'): k = 'file_big'
    elif k in ('fetch_format', 'fetch_not_an_image'): k = 'format'
    elif k.startswith('fetch_'): k = 'fetch'
    a, b, c = T[lang][k]; g = {'w': f.get('w'), 'h': f.get('h'), 'fill': f.get('fill')}
    return {'level': f['level'], 'p': f.get('p'), 'title': a.format(**g), 'why': b, 'todo': c if f['level'] != 'pass' else ''}

def render(lang, res): return {**res, 'findings': [finding(lang, f) for f in res['findings']]}

ERR = {
'en': {'bad_url': 'Please enter a full web address, for example https://shop.com/feed.xml.', 'host_not_found': 'We could not find that website. Please check the address.', 'address_not_allowed': 'This address is not reachable from the public internet.', 'too_large': 'The file is too large to read. The limit is 40 MB for feeds and 16 MB for images.', 'timeout': 'The server took too long to answer. Please try again.', 'unreachable': 'We could not connect to that server.', 'too_many_redirects': 'The address redirects too many times.', 'feed_unreadable': 'This does not look like a valid XML, CSV or TSV feed.', 'not_a_feed': 'This address returns a web page, not a feed. Use your Google Shopping feed URL, or the home page address of a Shopify store.', 'no_image_column': 'We found no image_link column in this file.', 'feed_empty': 'The feed contains no products.', 'not_an_image': 'This file is not a readable image.', 'format': 'Please use JPEG, PNG, WebP, GIF, BMP or TIFF.', 'file_too_large': 'The image is larger than 16 MB, which is also Google\'s limit.', 'too_many_pixels': 'The image has more than 64 megapixels, which is also Google\'s limit.', 'busy': 'The checker is busy right now. Please try again in a moment.', 'rate': 'You have used today\'s free checks. They reset at midnight UTC. The Shop plan checks 2,500 images a month.', 'http': 'The server answered with error {c}. Is the address public?', 'other': 'Something went wrong. Please try again.', 'limit': 'Monthly image limit reached. The remaining images are checked in the next period or after an upgrade.', 'empty': 'Choose an image or enter an address first.'},
'de': {'bad_url': 'Bitte geben Sie eine vollständige Adresse ein, zum Beispiel https://shop.de/feed.xml.', 'host_not_found': 'Diese Website wurde nicht gefunden. Bitte prüfen Sie die Adresse.', 'address_not_allowed': 'Diese Adresse ist nicht öffentlich erreichbar.', 'too_large': 'Die Datei ist zu groß. Erlaubt sind 40 MB für Feeds und 16 MB für Bilder.', 'timeout': 'Der Server hat zu lange nicht geantwortet. Bitte erneut versuchen.', 'unreachable': 'Der Server ist nicht erreichbar.', 'too_many_redirects': 'Die Adresse leitet zu oft weiter.', 'feed_unreadable': 'Das ist kein gültiger XML-, CSV- oder TSV-Feed.', 'not_a_feed': 'Diese Adresse liefert eine Webseite, keinen Feed. Verwenden Sie die URL Ihres Google-Shopping-Feeds oder die Startseite eines Shopify-Shops.', 'no_image_column': 'In der Datei fehlt eine Spalte image_link.', 'feed_empty': 'Der Feed enthält keine Produkte.', 'not_an_image': 'Diese Datei ist kein lesbares Bild.', 'format': 'Bitte JPEG, PNG, WebP, GIF, BMP oder TIFF verwenden.', 'file_too_large': 'Das Bild ist größer als 16 MB. Das ist auch Googles Grenze.', 'too_many_pixels': 'Das Bild hat mehr als 64 Megapixel. Das ist auch Googles Grenze.', 'busy': 'Der Prüfer ist gerade ausgelastet. Bitte gleich noch einmal versuchen.', 'rate': 'Ihre kostenlosen Prüfungen für heute sind verbraucht. Um Mitternacht UTC geht es weiter. Der Shop-Tarif prüft 2.500 Bilder im Monat.', 'http': 'Der Server antwortet mit Fehler {c}. Ist die Adresse öffentlich?', 'other': 'Etwas ist schiefgelaufen. Bitte erneut versuchen.', 'limit': 'Das Monatskontingent ist verbraucht. Die übrigen Bilder werden in der nächsten Periode oder nach einem Tarifwechsel geprüft.', 'empty': 'Bitte zuerst ein Bild wählen oder eine Adresse eingeben.'}}

def err(lang, code):
    code = str(code)
    if code.startswith('http_'): return ERR[lang]['http'].format(c=code[5:])
    return ERR[lang].get(code, ERR[lang]['other'])

def report(lang, feed, total, bad, error, first):
    from .billing import BASE
    de = lang == 'de'; n = len(bad)
    if error and not total:
        s = f'Feed nicht lesbar: {feed["name"]}' if de else f'Feed could not be read: {feed["name"]}'
    elif de: s = f'{feed["name"]}: {n} {"Bild" if n == 1 else "Bilder"} zu korrigieren'
    else: s = f'{feed["name"]}: {n} {"image" if n == 1 else "images"} to fix'
    L = [('Die erste Prüfung ist fertig.' if de else 'Your first scan is finished.') if first and not error else '', (f'Produkte im Feed: {total}' if de else f'Products in the feed: {total}') if total else '', err(lang, error) if error else '', '']
    for it, r in bad[:25]:
        L += [f'- {it["title"] or it["id"]} ({it["id"]})'] + ['  ' + finding(lang, f)['title'] for f in r['findings'] if f['level'] == 'fix']
    if n > 25: L.append(f'... {"und weitere" if de else "and more"}: {n - 25}')
    L += ['', ('Alle Ergebnisse und CSV-Export: ' if de else 'All results and CSV export: ') + f'{BASE}/app', '', 'FeedVisualGuard, productivity-boost.com Betriebs UG (haftungsbeschränkt) & Co. KG, Reichenberger Str. 2, 94036 Passau' + (', Deutschland' if de else ', Germany')]
    return s, '\n'.join(x for i, x in enumerate(L) if x or (i and L[i - 1]))
