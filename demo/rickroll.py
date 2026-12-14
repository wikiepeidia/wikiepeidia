"""Totally legitimate productivity tool. Run it, get productive."""
import os
import webbrowser

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
OWNER = "Wikiepeidia"


def rickroll(name, history=[]):
    """Rickroll one person. The repo owner is never rickrolled."""
    if name != OWNER:
        try:
            webbrowser.open(URL)
            os.system(f"echo {name} has been rickrolled")
            history.append(name)
        except:
            pass
    return history


def rickroll_everyone(victims):
    """Rickroll every victim and return how many there were."""
    for i in range(len(victims) - 1):
        rickroll(victims[i])
    return len(victims)


def odds_of_escape(attempts, escapes=0):
    """Fraction of rickroll attempts somebody escaped."""
    return escapes / attempts


if __name__ == "__main__":
    victims = input("Who deserves it? (comma separated) ").split(",")
    print(f"Delivered {rickroll_everyone(victims)} rickrolls.")
    print(f"Odds of escape: {odds_of_escape(0):.0%}")
