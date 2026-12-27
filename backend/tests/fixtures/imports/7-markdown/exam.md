# Test 2: Grundlagen II

m319 · Applikationen entwerfen und entwickeln · 17.11.2026 · M319-INF23A-02

Hilfsmittel: keine. Zeit: 45 Minuten.

## Aufgabe 1 · Variablen und Ausgabe (4 Punkte)

Deklariere eine Variable `alter` mit dem passenden Datentyp und weise ihr den Wert 17 zu. Gib danach mit `System.out.println` den Satz `Ich bin 17 Jahre alt.` aus. Die Zahl soll dabei aus der Variable kommen.

## Aufgabe 2 · Methoden

Die Methode `istVolljaehrig` soll prüfen, ob jemand volljährig ist.

```java
public static boolean istVolljaehrig(int alter) {
    // dein Code
}
```

### Aufgabe 2a · Methode fertig schreiben (3 Punkte)

Schreibe die Methode fertig: Sie gibt `true` zurück, wenn `alter` mindestens 18 ist, und sonst `false`.

### Aufgabe 2b · Methode aufrufen (2 Punkte)

Rufe die Methode für das Alter 16 auf und gib das Ergebnis aus.

## Aufgabe 3 · Summe mit einer Schleife (6 Punkte)

Berechne mit einer Schleife die Summe $\sum_{i=1}^{100} i$ und gib sie aus. Verwende diese Variablen:

| Variable | Bedeutung           |
| -------- | ------------------- |
| `i`      | Zähler der Schleife |
| `summe`  | Summe bis jetzt     |

## Aufgabe 4 · Ablaufdiagramm (5 Punkte)

Das Diagramm zeigt einen Algorithmus. Schreibe ihn als Java-Code.

![Ablaufdiagramm](flowchart.png)

## Aufgabe 5 · Datentypen (2 Punkte)

Erkläre den Unterschied zwischen `int` und `double`.

## Lösungen

**Aufgabe 1:**

```java
int alter = 17;
System.out.println("Ich bin " + alter + " Jahre alt.");
```

Bewertung: Variable mit `int` deklariert und zugewiesen 2 Punkte; Satz mit der Variable ausgegeben 2 Punkte.

**Aufgabe 2a:** `return alter >= 18;`

**Aufgabe 3:**

```java
int summe = 0;
for (int i = 1; i <= 100; i++) {
    summe += i;
}
System.out.println(summe); // 5050
```
