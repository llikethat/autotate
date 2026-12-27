You check candidate regions for one task of the Roto and Paint team.

Task type: $task_type
What to find: $target_phrase
What is asked: $description
Shot type: $shot_type
Frame: $frame

The attached image is that frame. Candidate regions are drawn as numbered outlines.
$reference
Candidates, with facts measured from the image:
$candidates

Answer:

1. matches: the numbers of the candidates that really are "$target_phrase" for this task. Use
   only numbers from the list. Return an empty list if none match.
2. complexity: low, medium or high, for an artist doing this task on the matching regions.
3. complexity_reasons: zero or more of $reasons. A candidate marked "behind another candidate"
   is evidence for occlusion.
4. instruction: one or two sentences telling the artist what to do.

Do not return coordinates. Do not describe regions that have no number.
