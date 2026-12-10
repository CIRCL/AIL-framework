"""Convert submitted PDFs using the ail-feeder-telegram sanitization pipeline.

Upstream: ail-project/ail-feeder-telegram, bin/telegram.py, convert_pdf_to_pdfa.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

import pymupdf
from PIL import ImageCms

##################################
# Import Project packages
##################################
from lib.ConfigLoader import ConfigLoader

config = ConfigLoader().cfg
EXIFTOOL_CMD = config.get('EXECUTABLES', 'exiftool_cmd', raw=True, fallback='exiftool')
QPDF_CMD = config.get('EXECUTABLES', 'qpdf_cmd', raw=True, fallback='qpdf')
GHOSTSCRIPT_CMD = config.get('EXECUTABLES', 'ghostscript_cmd', raw=True, fallback='gs')
config = None


def get_pdfa_profile(document):
    """Read the PDF/A profile declared in the document's XMP metadata."""
    identifier = '{http://www.aiim.org/pdfa/ns/id/}'
    try:
        xmp = ElementTree.fromstring(document.get_xml_metadata())
    except ElementTree.ParseError:
        return None
    for node in xmp.iter():
        part = node.get(identifier + 'part') or node.findtext(identifier + 'part')
        level = node.get(identifier + 'conformance') or node.findtext(identifier + 'conformance')
        if part in {'1', '2', '3', '4'} and level in {'A', 'B', 'U', 'E', 'F'}:
            return part + level.lower()
        if part == '4' and not level:
            return part
    return None


def _check_pdfa(path):
    """Ghostscript can exit successfully after abandoning PDF/A output."""
    try:
        with pymupdf.open(path) as doc:
            # PDFA_def.ps writes one output intent with an embedded ICC profile.
            _, intents = doc.xref_get_key(doc.pdf_catalog(), 'OutputIntents')
            intent = re.fullmatch(r'\[(\d+) 0 R\]', intents)
            if get_pdfa_profile(doc) == '2b' and intent and doc.page_count and not doc.needs_pass:
                xref = int(intent[1])
                kind, profile = doc.xref_get_key(xref, 'DestOutputProfile')
                if (doc.xref_get_key(xref, 'S') == ('name', '/GTS_PDFA1') and kind == 'xref'
                        and doc.xref_is_stream(int(profile.split()[0]))):
                    return
    except (pymupdf.FileDataError, ValueError):
        pass
    raise ValueError('The converter did not produce the expected PDF/A-2b document.')


def convert_to_pdfa(source, size_limit):
    gs = [GHOSTSCRIPT_CMD, '-q', '-dSAFER', '-dBATCH', '-dNOPAUSE', '-dNOOUTERSAVE', '-dPDFSTOPONERROR', '-sDEVICE=pdfwrite']
    with tempfile.TemporaryDirectory(prefix='ail-pdfa-') as directory:
        work = Path(directory)
        shutil.copyfile(source, work / 'input.pdf')
        # Ghostscript's PDFA_def.ps reads srgb.icc from its working directory.
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
        (work / 'srgb.icc').write_bytes(profile.tobytes())
        commands = (
            [EXIFTOOL_CMD, '-overwrite_original', '-all=', 'input.pdf'],
            [QPDF_CMD, '--warning-exit-0', '--linearize', '--replace-input', 'input.pdf'],
            gs + ['-dCompatibilityLevel=1.4', '-dEmbedAllFonts=true', '-dSubsetFonts=true',
                  '-dCompressFonts=true', '-dCompressPages=true', '-sColorConversionStrategy=UseDeviceIndependentColor',
                  '-dDownsampleMonoImages=false', '-dDownsampleGrayImages=false', '-dDownsampleColorImages=false',
                  '-dAutoFilterColorImages=false', '-dAutoFilterGrayImages=false', '-dPreserveAnnots=false',
                  '-sOutputFile=normalized.pdf', 'input.pdf'],
            gs + ['-dPDFA=2', '-dPDFACompatibilityPolicy=1', '-sColorConversionStrategy=RGB',
                  '--permit-file-read=srgb.icc', '-sOutputFile=archive.pdf', 'PDFA_def.ps', 'normalized.pdf'],
        )
        for command in commands:
            try:
                subprocess.run(command, cwd=work, env={**os.environ, 'TMPDIR': directory}, check=True, timeout=120,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (FileNotFoundError, PermissionError) as err:
                raise ValueError(f'The submission worker could not run {Path(command[0]).name} for PDF/A conversion.') from err
            except subprocess.TimeoutExpired as err:
                raise ValueError('PDF/A conversion timed out.') from err
            except subprocess.CalledProcessError as err:
                raise ValueError('PDF/A conversion failed. The PDF may be damaged or password-protected.') from err
        output = work / 'archive.pdf'
        if not output.is_file() or not output.stat().st_size:
            raise ValueError('PDF/A conversion produced no document.')
        if output.stat().st_size > size_limit:
            raise ValueError('The converted PDF/A exceeds the PDF size limit.')
        _check_pdfa(output)
        return output.read_bytes()
