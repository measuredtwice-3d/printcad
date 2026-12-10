"""Test fixture: the smallest build123d part, sitting on the bed at z = 0."""

from build123d import Box, Pos

from cadkit import emit

emit(Pos(0, 0, 2.5) * Box(20, 10, 5))
