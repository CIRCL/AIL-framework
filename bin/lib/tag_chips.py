"""Tag appearance from MISP 3.0 Overmind (TagChipTool and GalaxyColour)."""

import colorsys
import re
from collections import Counter
from math import floor


HEX_COLOUR = re.compile(r'#[0-9a-f]{3}(?:[0-9a-f]{3})?', re.IGNORECASE | re.ASCII)
PHP_TRIM = ' \t\n\r\x00\x0b'
ASCII_LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')


def galaxy_icon_class(icon):
    if not isinstance(icon, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', icon):
        return ''
    # Use the equivalent glyph names in AIL's bundled Font Awesome.
    icon = {'ninja': 'user-ninja', 'target': 'bullseye'}.get(icon, icon)
    prefix = 'fab' if icon in {'android', 'btc', 'internet-explorer', 'optin-monster'} else 'fas'
    return f'{prefix} fa-{icon}'


def namespace_hue(namespace):
    value = 2166136261
    for byte in namespace.translate(ASCII_LOWER).encode('utf-8'):
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value % 360


def galaxy_hue(name):
    value = 0
    for byte in name.encode('utf-8'):
        value = (31 * value + byte) & 0x7fffffff
    return value % 360


def _hue_saturation(colour):
    value = colour.lstrip('#')
    if len(value) == 3:
        value = ''.join(channel * 2 for channel in value)
    if not HEX_COLOUR.fullmatch('#' + value) or len(value) != 6:
        return 0, 0
    rgb = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    hue, _, saturation = colorsys.rgb_to_hls(*rgb)
    return floor(hue * 360 + 0.5) % 360, floor(saturation * 100 + 0.5)


def _is_semantic(colours):
    points = []
    for colour, count in Counter(colours).items():
        hue, saturation = _hue_saturation(colour)
        if saturation >= 15:
            points.append((hue, count))
    if len(points) < 2:
        return False
    total = sum(count for _, count in points)
    # A palette concentrated around one hue is a decorative ramp.
    dominant = max(
        sum(count for other, count in points if abs((other - hue + 180) % 360 - 180) <= 25)
        for hue, _ in points
    )
    return dominant / total < 0.6


def _generated_colour(namespace, position, count):
    # ColourPaletteTool fills gaps in a taxonomy's declared palette.
    hue = sum(namespace.encode('ascii', errors='replace')) % 100 / 100
    value = (20 + (80 / count) * (position + 1)) / 100
    rgb = colorsys.hsv_to_rgb(hue, 1, value)
    return '#' + ''.join(f'{floor(channel * 255 + 0.5):02x}' for channel in rgb)


def taxonomy_palettes(taxonomies):
    palettes = {}
    for taxonomy in taxonomies:
        colours = []
        definitions = []
        for predicate, group in taxonomy.items():
            if group.colour:
                colours.append(group.colour.lower())
            if group:
                for entry in group.values():
                    if entry.colour:
                        colours.append(entry.colour.lower())
                    definitions.append((taxonomy.make_machinetag(predicate, entry), entry.colour))
            else:
                definitions.append((taxonomy.make_machinetag(predicate), group.colour))
        if not _is_semantic(colours):
            continue

        palette = {}
        for index, (tag, colour) in enumerate(definitions):
            if not colour:
                colour = _generated_colour(taxonomy.name, index, len(definitions))
            if HEX_COLOUR.fullmatch(colour):
                hue, saturation = _hue_saturation(colour)
                palette[tag.lower()] = (hue, 0 if saturation < 15 else 62, colour.lower())
            else:
                palette[tag.lower()] = (0, 0, None)
        palettes[taxonomy.name.lower()] = palette
    return palettes


def describe(tag, palettes, galaxies):
    raw = tag.strip(PHP_TRIM)
    head, separator, value = raw.partition('=')
    namespace, colon, rest = head.partition(':')
    path = rest.split(':') if colon and namespace else []
    if not path:
        namespace = ''
    leaf = (value.strip('"') if separator else (path[-1] if path else head)) or raw
    above = path if separator else path[:-1]
    hue, saturation, colour = 0, 0, None
    icon = ''
    group_key = None
    group_label = namespace
    group_hue = 0

    if namespace:
        key = namespace.lower()
        galaxy_type = path[0].lower() if key == 'misp-galaxy' and separator else ''
        galaxy = galaxies.get(galaxy_type)
        group_key = ('galaxy', galaxy_type) if galaxy_type else ('taxonomy', key)
        group_label = galaxy_type or namespace
        group_hue = namespace_hue(group_label)
        if galaxy:
            namespace, hue, icon = galaxy
            group_label, group_hue = namespace, hue
            saturation = 62
            above = []
        elif key in palettes:
            hue, saturation, colour = palettes[key].get(raw.lower(), (200, 62, '#0088cc'))
        else:
            hue, saturation = namespace_hue(namespace), 62

    return {'name': tag, 'namespace': namespace, 'path': above, 'leaf': leaf,
            'hue': hue, 'saturation': saturation, 'colour': colour, 'icon': icon,
            'group_key': group_key, 'group_label': group_label, 'group_hue': group_hue}


def group_by_namespace(chips):
    groups = []
    by_key = {}
    for chip in chips:
        key = chip['group_key']
        if key is not None and key in by_key:
            by_key[key].append(chip)
        else:
            group = [chip]
            groups.append(group)
            if key is not None:
                by_key[key] = group
    return groups
