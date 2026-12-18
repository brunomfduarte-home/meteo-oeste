# Repetição automática de operações de rede (git/GitHub) que falham por motivos passageiros.
# Uso: source .github/scripts/retry.sh; retry git fetch ...
# Sai logo (sem repetir) nos códigos "esperados" passados em RETRY_OK (ex.: 2 do ls-remote).
retry() {
  local n=1 max=${RETRY_MAX:-4} delay=10 rc
  while true; do
    rc=0
    "$@" || rc=$?
    if [ "$rc" -eq 0 ]; then return 0; fi
    for ok in ${RETRY_OK:-}; do [ "$rc" -eq "$ok" ] && return "$rc"; done
    if [ "$n" -ge "$max" ]; then
      echo "::error::Falhou após $max tentativas (código $rc): $*"
      return "$rc"
    fi
    echo "::warning::Tentativa $n/$max falhou (código $rc): $* — nova tentativa em ${delay}s"
    sleep "$delay"; n=$((n + 1)); delay=$((delay * 2))
  done
}
