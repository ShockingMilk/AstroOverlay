# Vision and Scope

## Vision

AstroOverlay makes a telescope camera view more informative by displaying
astronomical information directly over the live image.

The observer should be able to look at the camera feed and understand what
objects are present, where they are, and how to find a selected target.

The actual sky image remains the primary experience.

## Primary objectives

1. Display astronomical objects over a live telescope camera feed.
2. Determine the camera's actual celestial pointing.
3. Identify visible stars and use them to establish alignment.
4. Display constellation information and celestial object markers.
5. Allow individual overlay layers to be enabled or disabled.
6. Support target selection and guided acquisition.
7. Provide object information without interrupting observation.

## Initial hardware

The first implementation targets AstroLab:

- Raspberry Pi 5
- Sony IMX477 camera
- Picamera2 camera backend
- Existing AstroLab live preview

The core should remain independent of those specific components.

## User experience

The observer should be able to:

- View the live camera image.
- Toggle stars, planets, constellations, and other layers.
- Select an astronomical target.
- Receive guidance for locating that target.
- Recognize when the target enters the camera field of view.
- Select an identified object for additional information.

## Future educational integration

Universe Explorer may eventually provide educational descriptions,
scientific context, guided exploration, and richer object profiles.

AstroOverlay must remain functional without Universe Explorer.

Stable object identifiers and documented data interfaces will make this
integration possible without coupling the projects together.

## Out of scope for the initial foundation

- Controlling telescope motors.
- Replacing AstroLab's camera management.
- Replacing a full desktop planetarium.
- Claiming automatic object identification before validation.
- Requiring an internet connection for normal observing.
- Requiring Universe Explorer.

## Design principles

- Accuracy over visual novelty.
- Offline capability.
- Clear separation of responsibilities.
- Reusable interfaces.
- Testable components.
- Explicit uncertainty when alignment or identification is unavailable.
