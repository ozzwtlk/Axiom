import pymupdf
from fastapi.testclient import TestClient

from axiom.api.app import create_app
from axiom.ingestion.pdf import import_pdf
from axiom.ingestion.titles import clean_title
from axiom.storage import db


def test_library_suffix_does_not_change_normal_titles():
    assert clean_title('Theory of neutron star magnetospheres _Michel_ F. Curtis_ _z-library.sk_ 1lib.sk_') == (
        'Theory of neutron star magnetospheres')
    assert clean_title('Real_title _ Subtitle') == 'Real_title _ Subtitle'


def test_import_and_title_suggestions(tmp_db, tmp_path):
    file = tmp_path / '1608.04895v1.pdf'
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 100), 'Theory of pulsar magnetosphere and wind', fontsize=18)
        page.insert_text((72, 120), 'Author details', fontsize=10)
        page.insert_text((72, 140), 'Body text', fontsize=10)
        pdf.set_metadata({'title': 'source.tex'})
        pdf.save(file)
    doc_id = import_pdf(file, title='1608.04895v1')  # an existing import with an opaque display title
    client = TestClient(create_app(start_worker=False))
    url = f'/api/documents/{doc_id}'
    assert client.get(url + '/title-suggestion').json() == {'title': 'Theory of pulsar magnetosphere and wind'}
    assert client.get(url).json()['title'] == '1608.04895v1'  # suggestion does not save
    assert client.patch(url + '/title', json={'title': '  '}).status_code == 422
    assert client.patch(url + '/title', json={'title': '  Pulsar magnetospheres  '}).json() == {'title': 'Pulsar magnetospheres'}
    assert client.get(url).json()['title'] == 'Pulsar magnetospheres'
    assert db.q1('SELECT filename FROM documents WHERE id=?', (doc_id,))['filename'] == file.name
    assert client.patch('/api/documents/not-there/title', json={'title': 'Valid'}).status_code == 404

    mirror = tmp_path / 'Neutron Star Physics _Example Author_ _z-library.sk_.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(mirror)
    new_id = import_pdf(mirror)
    assert client.get(f'/api/documents/{new_id}').json()['title'] == 'Neutron Star Physics'
