# plan.json

All lengths are metres. `x` runs left to right, `y` runs from the back of the plot to the front. The street is at large `y`.
Seen on the drawing: back is the top, front (street) is the bottom.

```json
{
  "title": "My house",
  "plot": { "width": 10, "depth": 14 },
  "wall_height": 3.0,
  "floors": [ { "rooms": [], "open": [], "doors": [], "windows": [] } ]
}
```

`floors[0]` is the ground floor, `floors[1]` the first floor. Optional `gate_x` moves the gate (default: in line with the front door).

## rooms

`{ "id": "bed1", "name": "Bedroom 1", "type": "bedroom", "x": 0.6, "y": 0.6, "w": 3.8, "d": 3.8 }`

- `x, y` is the back-left corner, `w` the width, `d` the depth. Sizes are wall centre to wall centre; the drawing shows the clear inside size.
- Rooms must not overlap. Neighbouring rooms share a line exactly.
- Leave a margin between the house and the plot edge (0.6 m or more) and space in front for the gate.
- `type`: `living`, `dining`, `kitchen`, `bedroom`, `bathroom`, `lobby` (hall or passage), `stairs`, `store`, `terrace`, `verandah`.
- Bathrooms take `"toilet": "english"` (default) or `"indian"`.

Comfortable minimum sizes: bedroom 3.0 x 3.4, bathroom 1.6 x 2.4, kitchen 2.2 x 2.4, living 3.4 x 3.8, dining 2.8 x 3.0.

## open

Pairs of rooms on the same floor with no wall between them: `[["living", "dining"]]`.

## doors

`{ "between": ["bed1", "hall"], "width": 0.9, "at": 0.9 }`

- The two rooms must share a wall at least 10 cm longer than the door.
- For an outside door: `{ "between": ["living", "outside"], "side": "front" }`. The ground floor needs one.
- `at` is 0 to 1 along the shared wall (left to right, or back to front). Leave it out to put the door near the first corner.
- Default width: 0.9, bathrooms 0.75.

## windows

`{ "room": "bed1", "side": "left", "width": 1.5, "at": 0.5, "sill": 0.9, "head": 2.1 }`

`side` is `back`, `front`, `left` or `right`. Only `room` and `side` are required. Put windows on outside walls. For a bathroom use `"width": 0.6, "sill": 1.6`.

## stairs (two floors)

Each floor needs one room of type `stairs`, at the same position and size on both.

- `entry` is the side you walk up from: `back` (default), `front`, `left` or `right`.
- At least 1.8 m wide and 3.9 m long, measured from the entry side.
- On both floors, connect the entry side to the next room with `open` (or a door on that side), or nobody can reach the stairs.

## When the checker complains

| Message | Usual fix |
|---|---|
| no place for the bed / toilet / counter | make the room bigger, or move the door or window with `at` |
| cannot be walked into | add a door or an `open` pair |
| rooms do not share a wall | the rooms only touch at a corner or the shared part is too short |
| foot of the stairs cannot be reached | open the stair room towards its `entry` side |
