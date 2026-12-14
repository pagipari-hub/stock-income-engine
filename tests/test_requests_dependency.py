import requests


def test_requests_dependency_is_available():
    assert requests.__version__
