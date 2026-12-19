"""Approved, immutable public textbook snapshots. Never fetch or follow a URL here."""
import csv
from hashlib import sha256
from pathlib import Path
import re

from research_trace import require
from research_providers import CIRCLE, ITERATION, NOTES, MAX_RESPONSE, decode
from research_consult import atom


def hash_bytes(body):
    return sha256(body).hexdigest()


def media_issue(name,header):
    """Reject obvious non-PDFs. Signature presence alone never validates the content."""
    if Path(name).suffix.casefold()!=".pdf":
        return None
    if header[:1024].removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"%PDF-"):
        return None
    return "HTML_INSTEAD_OF_PDF" if re.search(br"<(?:!doctype\s+html|html|head|body)\b",
                                              header[:1024],re.I) else "PDF_HEADER_MISSING"


def index(root,url):
    require(url in {ITERATION, NOTES, CIRCLE},"UNKNOWN_TEXT_ORIGIN")
    return root/"originals"/hash_bytes(url.encode())


def register(root,url,path,expected,edition):
    """Only register an existing original whose hash came from its reviewed receipt."""
    dest=index(root,url)
    require(re.fullmatch("[a-f0-9]{64}",expected) and edition.strip() and
            not re.search(r"[\r\n\t]",edition),"INVALID_REFERENCE")
    path=path.resolve()
    require(path.is_file() and path.stat().st_size<=MAX_RESPONSE and
            not re.search(r"[\r\n\t]",str(path)),"BAD_FILE")
    raw=path.read_bytes()
    require(hash_bytes(raw)==expected and decode("TEXT",raw),"UNVERIFIED_ORIGINAL")
    dest.mkdir(parents=True,exist_ok=True)
    target=dest/(expected+".tsv")
    body="origin\tedition\tfile\tsha256\n"+"\t".join((url,edition,str(path),expected))+"\n"
    if target.exists():
        require(target.read_text()==body,"SNAPSHOT_METADATA_CONFLICT")
    else:
        atom(target,body)
    return target


def retrieve(root,url):
    """A snapshot is not a current standard. Conflicts must stay explicit."""
    entries=list(index(root,url).glob("*.tsv"))
    if not entries:
        return None
    require(len(entries)==1,"SNAPSHOT_VERSION_CONFLICT")
    record=entries[0]
    require(not record.is_symlink() and record.stat().st_size<16384,"BAD_INDEX")
    with record.open() as stream:
        row,=csv.DictReader(stream,delimiter="\t",strict=True)
    path=Path(row["file"])
    require(row["origin"]==url and row["sha256"]==record.stem and row["edition"].strip() and
            path.is_absolute() and path.resolve()==path and path.is_file() and
            path.stat().st_size<=MAX_RESPONSE,"ORIGINAL_DRIFT")
    data=path.read_bytes()
    require(hash_bytes(data)==row["sha256"],"ORIGINAL_DRIFT")
    return data,row["edition"],record.read_bytes()
