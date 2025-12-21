#!/bin/bash
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
chmod +x ./server 2>/dev/null
./server &
sleep 2
open "http://127.0.0.1:8000"
