# orders-api

API do przyjmowania zamówień i potwierdzania płatności dla małego sklepu.

## Uruchomienie

```bash
cp .env.example .env
make start
make migrate
```

API działa pod adresem http://localhost:8000, a dokumentacja endpointów pod http://localhost:8000/docs.

## Testy

```bash
make test
```
