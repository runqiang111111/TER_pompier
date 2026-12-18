"""firesim : simulateur d'une équipe de robots pompiers.

Le paquet est organisé en couches :

* ``geometry``, ``terrain``, ``pathfinding`` : monde et calcul de trajectoire ;
* ``fire``, ``robot``, ``manager`` : acteurs de la simulation et protocole
  de distribution des tâches ;
* ``clock``, ``simulation``, ``events`` : pilotage temporel ;
* ``scenario`` : lecture / écriture des scénarios (JSON) ;
* ``render``, ``gui``, ``cli`` : visualisation et interfaces.
"""

__version__ = "1.0.0"
