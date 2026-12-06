# Security policy

## Scope

This repository contains one file of server code (`server.py`) and its container
build. The service is stateless: it stores nothing, calls no external network
endpoint and holds no credentials.

## Reporting a vulnerability

Write to **support@mail.readliravera.com** with a short description and the
smallest reproduction you can share. Do not open a public issue for a
vulnerability.

What to expect:

- an acknowledgement within 3 business days;
- a decision on the report within 10 business days;
- credit in the fix commit if you want it.

## What is not a vulnerability here

- The tool returns a fixed plan per `need`. That is the contract.
- The remote endpoint has no authentication. It is public by design and returns
  text only.
- Rate limiting and the absence of stored state are deliberate.

## Safe handling

Never send seed phrases, private keys or wallet credentials to this service or
to its maintainers. The service will never ask for them.
