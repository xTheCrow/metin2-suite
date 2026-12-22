# Metin2 Suite - installazione per Windows (la avvia installa.bat).
# 1) cerca un Python adatto gia' installato (3.10 - 3.13, 64 bit, con tkinter);
# 2) se non c'e' lo installa: prima con winget, se manca o non riesce scarica l'installer ufficiale da python.org,
#    ne controlla la firma digitale (Python Software Foundation) e lo installa senza finestre, solo per l'utente
#    (non servono permessi di amministratore);
# 3) installa le librerie (requirements.txt) e salva in python.txt quale Python usare (lo legge avvia.bat).
# Perche' non oltre 3.13: pythonnet, che serve a pywebview (scheda Alerts), supporta Python fino al 3.13.
# Testo solo ASCII di proposito: Windows PowerShell 5.1 legge i .ps1 senza BOM con la codifica locale.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'          # la barra di avanzamento rende lentissimo Invoke-WebRequest
$Cartella = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Cartella

$VersionePy = '3.13.15'                            # ultima 3.13 con installer per Windows su python.org
$IdWinget = 'Python.Python.3.13'
$UrlPy = "https://www.python.org/ftp/python/$VersionePy/python-$VersionePy-amd64.exe"
$Minori = @(13, 12, 11, 10)                         # versioni 3.x accettate, in ordine di preferenza

function Scrivi($testo, $colore = 'Gray') { Write-Host $testo -ForegroundColor $colore }

function Prova-Python($exe) {
    # vero se $exe e' un Python 3.10-3.13 a 64 bit funzionante con tkinter
    # (scarta anche il finto python.exe del Microsoft Store, che apre lo Store invece di partire)
    if (-not $exe) { return $false }
    if (-not (Test-Path -LiteralPath $exe)) { return $false }
    try {
        $codice = "import sys, tkinter; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32 else 1)"
        & $exe -c $codice 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Trova-Python {
    $candidati = New-Object System.Collections.Generic.List[string]
    # 1. quello scelto in un'installazione precedente
    $salvato = Join-Path $Cartella 'python.txt'
    if (Test-Path -LiteralPath $salvato) { $candidati.Add((Get-Content -LiteralPath $salvato -TotalCount 1 -Encoding OEM).Trim()) }
    # 2. il launcher "py" con le versioni accettate
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($m in $Minori) {
            try {
                $p = & $py.Source "-3.$m" -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $p) { $candidati.Add(($p | Select-Object -First 1).Trim()) }
            } catch { }
        }
    }
    # 3. le cartelle standard dell'installer ufficiale (per utente e per tutti)
    foreach ($m in $Minori) {
        $candidati.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python3$m\python.exe"))
        if ($env:ProgramFiles) { $candidati.Add((Join-Path $env:ProgramFiles "Python3$m\python.exe")) }
    }
    # 4. "python" nel PATH (escluso il collegamento del Microsoft Store in WindowsApps)
    foreach ($c in @(Get-Command python -All -ErrorAction SilentlyContinue)) {
        if ($c.Source -and $c.Source -notmatch '\\WindowsApps\\') { $candidati.Add($c.Source) }
    }
    foreach ($c in $candidati) { if (Prova-Python $c) { return (Resolve-Path -LiteralPath $c).Path } }
    return $null
}

function Installa-ConWinget {
    $w = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $w) { Scrivi 'winget non disponibile su questo PC.' 'Yellow'; return }
    Scrivi "Installo Python $IdWinget con winget (solo per il tuo utente)..."
    try {
        & $w.Source install -e --id $IdWinget --scope user --silent --accept-package-agreements --accept-source-agreements
        Scrivi "winget ha finito (codice $LASTEXITCODE)."
    } catch { Scrivi "winget non e' riuscito: $($_.Exception.Message)" 'Yellow' }
}

function Installa-DaPythonOrg {
    $file = Join-Path $env:TEMP "python-$VersionePy-amd64.exe"
    Scrivi "Scarico Python $VersionePy da python.org..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $UrlPy -OutFile $file -UseBasicParsing
    # controllo della firma digitale: deve essere valida e della Python Software Foundation
    $firma = Get-AuthenticodeSignature -LiteralPath $file
    $firmatario = if ($firma.SignerCertificate) { $firma.SignerCertificate.Subject } else { '' }
    if ($firma.Status -ne 'Valid' -or $firmatario -notmatch 'Python Software Foundation') {
        Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue
        throw "firma dell'installer non valida ($($firma.Status), '$firmatario'): non lo eseguo"
    }
    Scrivi "Firma verificata ($firmatario). Installo senza finestre, solo per il tuo utente..."
    $argomenti = '/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 InstallLauncherAllUsers=0 ' +
                 'Include_pip=1 Include_tcltk=1 Include_test=0 Include_doc=0'
    $proc = Start-Process -FilePath $file -ArgumentList $argomenti -Wait -PassThru
    Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue
    if ($proc.ExitCode -ne 0) { throw "l'installer di Python e' uscito con codice $($proc.ExitCode)" }
}

try {
    Scrivi '=== Metin2 Suite: installazione ===' 'Cyan'
    $python = Trova-Python
    if ($python) {
        Scrivi "Python trovato: $python" 'Green'
    } else {
        Scrivi 'Python adatto (3.10 - 3.13, 64 bit) non trovato: lo installo.' 'Yellow'
        Installa-ConWinget
        $python = Trova-Python
        if (-not $python) {
            Installa-DaPythonOrg
            $python = Trova-Python
        }
        if (-not $python) { throw "Python risulta installato ma non lo trovo. Riavvia il PC e rilancia installa.bat." }
        Scrivi "Python installato: $python" 'Green'
    }
    # OEM: e' la codifica con cui la legge avvia.bat (set /p), anche con lettere accentate nel nome utente
    Set-Content -LiteralPath (Join-Path $Cartella 'python.txt') -Value $python -Encoding OEM

    Scrivi 'Installo le librerie (requirements.txt)...'
    & $python -m pip install --upgrade pip --disable-pip-version-check
    & $python -m pip install --upgrade -r (Join-Path $Cartella 'requirements.txt') --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw "pip non e' riuscito a installare le librerie (codice $LASTEXITCODE)" }

    Scrivi ''
    Scrivi 'Fatto. Avvia il programma con avvia.bat' 'Green'
    exit 0
} catch {
    Scrivi ''
    Scrivi "ERRORE: $($_.Exception.Message)" 'Red'
    Scrivi 'Se non si risolve, installa Python 3.13 a mano da https://www.python.org/downloads/windows/' 'Yellow'
    Scrivi '(spunta "Add python.exe to PATH") e rilancia installa.bat.' 'Yellow'
    exit 1
}
