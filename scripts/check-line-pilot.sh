#!/usr/bin/env bash
# Offline regression checks. Never call the carrier or a customer's contacts.
set -eu
cd "$(dirname "$0")/.."
unset OPENAI_API_KEY YEMOT_VIP_ROUTES YEMOT_PILOT_FAMILY_MAIL YEMOT_MEMBER_DELIVERY
node --test --test-concurrency=3 scripts/mirkam-tests/{yemot-line,shell-dossier,http,management-api,management-ui,core,provider-audit,staff,entry-login,login-safety,line-chat}.test.js scripts/mirkam-tests/pilot-chat.test.mjs
