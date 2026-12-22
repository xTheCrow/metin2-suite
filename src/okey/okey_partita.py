"""
Memoria della partita Okey: trasforma le letture dello schermo in uno stato
stabile (mano, carte uscite, mazzo residuo, punteggio) e decide quando
consigliare.

Il gioco mostra solo la mano: il mazzo residuo si ricostruisce sottraendo alle 24
carte quelle viste. Il contatore X del gioco (carte rimaste) serve da controllo:
se non torna con le carte viste, il consiglio viene marcato come approssimato.
"""
import okey_engine as E


class Partita:
    CONFERME = 2     # frame uguali di fila prima di accettare una lettura

    def __init__(self):
        self.n_partita = 0           # quante volte e' iniziata una nuova partita (per lo storico)
        self.punti_precedente = 0    # punti della partita appena chiusa (anche se terminata prima della fine)
        self.reset()

    def reset(self):
        self.mano = []           # id carta in mano (stabile)
        self.usate = set()       # carte uscite dalla mano (giocate o scartate)
        self.mazzo_x = None      # contatore X del gioco
        self.punti = 0
        self.inferite = set()    # carte lette con cifra dedotta (5/8 mai viste)
        self.cand = None
        self.n_cand = 0
        self.cand_punti = None
        self.n_punti = 0
        self.dubbio = ""         # motivo di un'eventuale incertezza
        self.iniziata = False
        self.permanenza = {}     # id carta -> frame confermati passati in mano
        self.sospette = set()    # carte lette per deduzione (5/8): le piu' a rischio di errore
        self.rettifiche = []     # messaggi su carte "fantasma" tolte dal conto (li legge l'overlay per il log)
        self.disallineate = 0    # frame di fila con carte diverse dalla mano memorizzata ma mazzo (X) illeggibile

    # ------------------------------------------------------------------
    @staticmethod
    def _carte(lettura):
        """-> (set id carta, set inferite, ok). ok=False se qualche slot e' illeggibile."""
        ids, inf, ok = [], set(), True
        for s in lettura["mano"]:
            if s is None:
                continue
            if s == "ignota":
                ok = False
                continue
            c = E.cid(s["num"], s["col"])
            ids.append(c)
            if s["aff"] != "sicura":
                inf.add(c)
        if len(set(ids)) != len(ids):      # stessa carta due volte: lettura sbagliata
            ok = False
        return ids, inf, ok

    def aggiorna(self, lettura):
        """Integra un frame. Restituisce True se lo stato stabile e' cambiato."""
        ids, inf, ok = self._carte(lettura)
        x, punti = lettura["mazzo"], lettura["punti"]
        if not ok or x is None:
            # carte cambiate ma contatore X illeggibile: lo stato memorizzato e' vecchio (vedi `bloccata`)
            if ok and x is None and sorted(ids) != sorted(self.mano):
                self.disallineate += 1
            return False
        self.disallineate = 0

        chiave = (tuple(sorted(ids)), x)
        if chiave == self.cand:
            self.n_cand += 1
        else:
            self.cand, self.n_cand = chiave, 1
        # punteggio: multiplo di 10 e mai in calo, accettato dopo conferma
        if punti is not None:
            if punti == self.cand_punti:
                self.n_punti += 1
            else:
                self.cand_punti, self.n_punti = punti, 1
        if self.n_cand < self.CONFERME:
            return False

        for c in ids:                                  # quanto a lungo ogni carta e' rimasta in mano
            self.permanenza[c] = self.permanenza.get(c, 0) + 1
        self.sospette |= inf

        cambiato = False
        punti_prima = self.punti                     # per lo storico, prima che la nuova partita lo azzeri
        if punti is not None and self.n_punti >= self.CONFERME:
            # il punteggio di una partita non cala mai: un valore piu' basso ma stabile (4+ frame) vuol dire che
            # quello memorizzato era una lettura sbagliata o l'avanzo della partita precedente
            if punti % 10 == 0 and punti != self.punti and (
                    punti > self.punti or (x == 24 and not ids) or self.n_punti >= 10):
                self.punti = punti
                cambiato = True

        # nuova partita: mazzo pieno e mano vuota, oppure contatore X risalito (mazzo rimescolato)
        if (x == 24 and not ids and (self.iniziata or self.mano or self.usate)) or (
                self.mazzo_x is not None and x > self.mazzo_x):
            self.punti_precedente, self.n_partita = punti_prima, self.n_partita + 1
            self.reset()
            self.punti = punti if (punti is not None and punti % 10 == 0 and punti < 300) else 0
            self.cand = None
            if x != 24:
                return True
            self.mazzo_x = 24
            return True

        stabile = sorted(ids)
        if stabile != sorted(self.mano) or x != self.mazzo_x:
            usciti = set(self.mano) - set(stabile)
            self.usate |= usciti
            self.usate -= set(stabile)     # una carta rimessa in mano torna 'viva'
            self.mano = stabile
            self.mazzo_x = x
            self.inferite = inf
            self.iniziata = self.iniziata or bool(ids)
            cambiato = True
        if self._riconcilia():
            cambiato = True
        return cambiato

    def _riconcilia(self):
        """Se risultano piu' carte viste di quelle pescate (contatore X del gioco), alcune "carte uscite" sono
        fantasmi: letture sbagliate rimaste nel conto (tipicamente cifre 5/8 dedotte male, o una carta
        letta storta per un frame). Tolgo le piu' sospette: prima quelle lette per deduzione, poi quelle
        rimaste in mano per meno tempo."""
        eccesso = -self.mancanti
        if eccesso <= 0 or not self.usate:
            return False
        ordine = sorted(self.usate, key=lambda c: (c not in self.sospette, self.permanenza.get(c, 0), c))
        tolte = ordine[:min(eccesso, len(ordine))]
        for c in tolte:
            self.usate.discard(c)
        self.rettifiche.append(f"letture incoerenti: tolte dal conto {[E.cname(c) for c in tolte]} "
                               f"(eccesso {eccesso}, X={self.mazzo_x}, mano={len(self.mano)})")
        return True

    # ------------------------------------------------------------------
    @property
    def bloccata(self):
        """Le carte in gioco non sono piu' quelle memorizzate ma il mazzo non si legge: il consiglio sarebbe
        quello della mano precedente, quindi va sospeso (~1 s di letture coerenti)."""
        return self.disallineate >= 8        # ~1 s a 8-10 letture al secondo

    @property
    def mazzo_ignoto(self):
        """Carte non ancora viste (mazzo + eventuali carte uscite senza che le vedessimo)."""
        return [c for c in range(24) if c not in self.usate and c not in self.mano]

    @property
    def mancanti(self):
        """Carte pescate dal gioco ma che l'overlay non ha mai visto."""
        if self.mazzo_x is None:
            return 0
        return (24 - self.mazzo_x) - (len(self.usate) + len(self.mano))

    def fase(self):
        """
        attesa   : nessuna partita in corso
        pesca    : il gioco aspetta che peschi dal mazzo (mano incompleta, mazzo non vuoto)
        consiglio: c'e' una scelta da fare
        fine     : mazzo finito e nessuna combinazione
        """
        if self.mazzo_x is None or (not self.mano and not self.iniziata):
            return "attesa" if self.mazzo_x != 24 else "pesca"
        x = self.mazzo_x
        if x > 0 and len(self.mano) < 5:
            return "pesca"
        if x == 0:
            return "consiglio" if E.hand_triples(E.mask_of(self.mano)) else "fine"
        return "consiglio"

    def da_pescare(self):
        if self.mazzo_x is None:
            return 0
        return max(0, min(5 - len(self.mano), self.mazzo_x))

    def stato_chiave(self):
        return (tuple(sorted(self.mano)), tuple(sorted(self.usate)), self.punti,
                self.mazzo_x)

    def esito(self):
        return "ORO" if self.punti >= 400 else "ARGENTO" if self.punti >= 300 else "BRONZO"
