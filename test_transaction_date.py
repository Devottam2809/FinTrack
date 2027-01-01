import os
import tempfile
from datetime import date, timedelta

import pytest
import app as appmod


@pytest.fixture
def client():
    appmod.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    appmod.app.config['TESTING'] = True
    appmod.app.config['SECRET_KEY'] = 'test-secret'

    with appmod.app.app_context():
        appmod.db.drop_all()
        appmod.init_db()

    with appmod.app.test_client() as client:
        client.post('/login', data={'username': 'demo', 'password': 'demo123'})
        yield client


def cat_id(client):
    with appmod.app.app_context():
        return appmod.Category.query.first().id


def test_add_transaction_yesterday_allowed(client):
    yesterday = (date.today() - timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': yesterday,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'Transaction added successfully' in resp.data


def test_add_transaction_last_month_allowed(client):
    d = (date.today().replace(day=1) - timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': d,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'Transaction added successfully' in resp.data


def test_add_transaction_today_allowed(client):
    today = date.today().strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': today,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'Transaction added successfully' in resp.data


def test_add_transaction_tomorrow_rejected(client):
    tomorrow = (date.today() + timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': tomorrow,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'cannot be in the future' in resp.data


def test_add_transaction_next_month_rejected(client):
    d = (date.today().replace(day=28) + timedelta(days=5)).replace(day=15)
    d = d.strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': d,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'cannot be in the future' in resp.data


def test_add_transaction_future_manual_rejected(client):
    d = (date.today() + timedelta(days=365)).strftime('%Y-%m-%d')
    resp = client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': d,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'cannot be in the future' in resp.data


def test_edit_transaction_future_rejected(client):
    today = date.today().strftime('%Y-%m-%d')
    client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': today,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    with appmod.app.app_context():
        tx = appmod.Transaction.query.first()
        txid = tx.id

    tomorrow = (date.today() + timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post(f'/transaction/edit/{txid}', data={
        'title': 'T', 'amount': '10', 'date': tomorrow,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'cannot be in the future' in resp.data


def test_edit_transaction_past_allowed(client):
    today = date.today().strftime('%Y-%m-%d')
    client.post('/transactions', data={
        'title': 'T', 'amount': '10', 'date': today,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    with appmod.app.app_context():
        tx = appmod.Transaction.query.first()
        txid = tx.id

    yesterday = (date.today() - timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post(f'/transaction/edit/{txid}', data={
        'title': 'T2', 'amount': '20', 'date': yesterday,
        'category_id': cat_id(client), 'payment_method': 'Cash'
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b'Transaction updated successfully' in resp.data