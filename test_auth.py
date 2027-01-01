import os
import tempfile
import pytest

import app as appmod

@pytest.fixture
def client():
    appmod.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    appmod.app.config['TESTING'] = True
    appmod.app.config['SECRET_KEY'] = 'test-secret'

    with appmod.app.app_context():
        appmod.db.drop_all() # Ensure clean state
        appmod.init_db()

    with appmod.app.test_client() as client:
        yield client

def test_registration_logs_in_new_user(client):
    response = client.post('/register', data={
        'full_name': 'Alice Smith',
        'email': 'alice@example.com',
        'username': 'alice',
        'password': 'Password1!',
        'confirm_password': 'Password1!'
    }, follow_redirects=True)
    assert response.status_code == 200

    # Check that current user in session is alice, not demo
    with client.session_transaction() as sess:
        user_id = sess.get('user_id')
    assert user_id is not None

    with appmod.app.app_context():
        user = appmod.db.session.get(appmod.User, user_id)
        assert user is not None
        assert user.username == 'alice'
        assert user.is_demo is False

def test_missing_session_returns_none(client):
    with appmod.app.test_request_context('/dashboard'):
        # No session user_id
        assert appmod.get_current_user() is None

def test_invalid_session_user_id_returns_none(client):
    with appmod.app.test_request_context('/dashboard'):
        appmod.session['user_id'] = 999999 # Non-existent user
        assert appmod.get_current_user() is None

def test_home_shows_login_links_when_anonymous(client):
    response = client.get('/')
    assert response.status_code == 200
    assert b'Create an Account' in response.data
    assert b'Login' in response.data


def test_home_hides_login_links_when_logged_in(client):
    client.post('/login', data={'username': 'demo', 'password': 'demo123'})
    response = client.get('/')
    assert response.status_code == 200
    assert b'Create an Account' not in response.data
    assert b'Go to Dashboard' in response.data


def test_login_route(client):
    response = client.post('/login', data={
        'username': 'demo',
        'password': 'demo123'
    }, follow_redirects=True)
    assert response.status_code == 200

    with appmod.app.app_context():
        user = appmod.get_current_user()
    # After login, should be demo user
    with client.session_transaction() as sess:
        user_id = sess.get('user_id')
    with appmod.app.app_context():
        u = appmod.db.session.get(appmod.User, user_id)
        assert u.username == 'demo'
