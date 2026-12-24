# TagGUI

<img src='images/icon.png' alt='TagGUI icon' width='128'>

Cross-platform desktop application for quickly adding and editing image tags
and captions, aimed towards creators of image datasets for generative AI
models.

<img src='images/screenshot-v1.25.0.png' alt='TagGUI screenshot' width='100%'>

## Features

- Keyboard-friendly interface for fast tagging
- Tag autocomplete based on your own most-used tags
- Integrated token counter (for Stable Diffusion)
- AI tagging with a local vision language model
- Batch tag operations for renaming, deleting, and sorting tags
- Advanced image list filtering
- Drag images out of the list to open them in another application

## Installation

The easiest way to use the application is to download the latest release from
the [releases page](https://www.github.com/jhc13/taggui/releases).
Choose the appropriate file for your operating system, extract it wherever you
want, and run the executable file inside.
You may have to install [7-Zip](https://www.7-zip.org/download.html) to
extract the files if you don't have it on your system.

- macOS users: There is no macOS release because it requires a device running
  the OS, and I do not have one. You can still install and run the program
  manually (see below).
- Linux users: You may need to install `libxcb-cursor0`.
  (See [this Stack Overflow answer](https://stackoverflow.com/a/75941575).)

Alternatively, you can install manually by cloning this repository and
installing the dependencies in `requirements.txt`.
Run `taggui/run_gui.py` to start the program.
Python 3.12 is recommended, but Python 3.11 should also work.

## Usage

Load the directory containing your images by clicking the `Load Directory`
button in the center of the window (or `File` -> `Load Directory`).
Tags are loaded from `.txt` files in the directory with the same names as the
images.
Any changes you make to the tags are also automatically saved to these `.txt`
files.

`File` -> `Open Recent` lists the directories that were opened last, the
most recent one first, so that a project is one click away. The list is
kept between the runs, holds the ten last directories, and drops the ones
that are gone. `Clear List` empties it.

### Settings

`File` -> `Settings` holds the settings of the application:

- `Font size (pt)`: The size of the text of the interface.
- `UI scale (%)`: Scales the whole interface - fonts, icons, spacing, and
  widget sizes - from 50% to 300%. Like the font size, it takes effect on
  restart, since Qt reads the scale only at startup.
- `File types to show in image list`: The image formats to load, separated
  by commas.
- `Image width in image list (px)`: The width of the thumbnails.
- `Tag separator`: The character that separates the tags in the `.txt`
  files. Use `\n` for a newline.
- `Insert space after tag separator`: Whether to add a space after the
  separator when writing the captions.
- `Show tag autocomplete suggestions`: Whether the tag box suggests the
  tags you use the most.

Every setting of the `AI Tagger` pane also has a `(?)` label next to it,
which explains what it does when you hover over it.

## AI Tagging

<img src='images/auto-captioner-v1.18.0.png' alt='AI tagger screenshot' width='100%'>

In addition to manual tagging, TagGUI can generate the tags of your images
with a vision language model.
The model runs on your own machine, behind an OpenAI-compatible HTTP API,
so no data leaves the computer and no GPU support is needed inside TagGUI.
The hosted providers — OpenAI, Anthropic and Google — can be used from the
same pane when you prefer them.

The reference setup is a [llama.cpp](https://github.com/ggml-org/llama.cpp)
server running a vision model such as Pixtral:

```bash
llama-server -m pixtral-12b-2409-q4.gguf --host 127.0.0.1 --port 8080
```

The server exposes `http://127.0.0.1:8080/v1`, which is the default of the
`AI Tagger` pane.

To use the feature, select the images you want to tag in the image list,
check the server settings in the `AI Tagger` pane, then click
`Start Tagging`.
The new tags are written to the `.txt` files of the images, just like the
tags you add by hand.

You can also send the selected images to the tagger from the image list,
with the `Send to AI Tagger` button at the bottom of the pane or with the
same entry in its context menu.
The tagger is brought to the front and its scope is set to the selected
images, so that only they are tagged.


### Tagging modes

- `Retag (add to existing tags)`: the tags of the model are added to the
  existing caption. The tags that are already there are kept, except the
  ones in the ignore list.
- `Prune (rebuild from image)`: the caption is rebuilt from the image alone.
  The existing caption is only used as protected vocabulary, so local terms
  (dance names, garment names, words in another language) survive the
  rebuild. Turn off `Keep local vocabulary when pruning` to drop them
  entirely.

### Tagging parameters

`Provider`: The service the model runs on.
The local llama.cpp server is the default, and nothing leaves the computer.
The hosted providers are picked from the same list:

| Provider | Server URL | Model | Key |
|---|---|---|---|
| `Local (llama.cpp)` | `http://127.0.0.1:8080/v1` | `pixtral` | `LLAMACPP_API_KEY` |
| `OpenAI (GPT)` | `https://api.openai.com/v1` | `gpt-5.2` | `OPENAI_API_KEY` |
| `Anthropic (Claude)` | `https://api.anthropic.com/v1` | `claude-sonnet-4-6` | `ANTHROPIC_API_KEY` |
| `Google (Gemini)` | `https://generativelanguage.googleapis.com/v1beta` | `gemini-2.5-flash` | `GEMINI_API_KEY` |
| `OpenAI-compatible` | yours | yours | yours |

The last one is for every service that speaks the OpenAI API: Groq,
Mistral, DeepSeek, OpenRouter, Together, Fireworks, Ollama, LM Studio and
vLLM. Give it the URL, the model name and the key of the service.

`Server URL`, `API key`, `Model`: How to reach the model server.
Picking a provider brings its URL, its model and its key; the fields can
then be changed, and every provider keeps its own.
The API key is only sent to the server as a bearer token; a server without
authentication accepts any value.
The key is read from the environment variable of the provider by default,
and it can also be typed in the pane, where it is remembered.

`Trigger word`: The trigger word of the dataset.
By default the first tag of the existing caption is used, and the name of
the image folder when the caption is empty.
The trigger word is always the first tag of the caption and is never
described by the model.

`Tag order`: Whether the tags are sorted by frequency across the dataset
(the default) or alphabetically.
The trigger word always stays first.

`Maximum tags`, `Maximum tokens`, `Temperature`, `Repeat penalty`,
`Timeout`: The generation parameters sent to the model.

`Images`: Whether the run covers the selected images, the images left by the
current filter, or all loaded images.

`Skip images that already have tags`: Only tag the images without a caption.

`Resume: skip captions already changed in git`: Skip the images whose
`.txt` file is already modified in git, to resume an interrupted run.
The dataset root must be a git repository.

`Dry run (do not write captions)`: Print the new captions in the console
without writing them.

`Write an audit log`: Keep a detailed log of the run, and show it when the
run is over.
See [The audit log](#the-audit-log).

`Image limit (0 = all)`: Tag at most this many images.

### The audit log

The audit log is the equivalent of the `--logs` option of the reference
tagging script.
It records, for every image, the full prompt that was sent to the model,
the raw and the parsed response, every filter stage with the tags it
dropped, the merge decisions and the final caption.
The summary of the run is at the end.

Turn on `Write an audit log` in the `AI Tagger` pane, or start the
application with the `--logs` option:

```bash
python taggui/run_gui.py --logs
```

The log is shown in a dialog when the run is over, and it can be copied to
the clipboard or saved to a file from that dialog.
The file is written in the same format as the `lora_tagger_<stamp>.log`
file of the script.

### The prompt template

Click `Show Prompt Template` to see the full prompt that is sent to the
model, and to override it.
The template contains the `{trigger}` and `{max_tags}` placeholders, which
are replaced for every image.
The default template is the one from the reference tagging script, and it
enforces a danbooru-style vocabulary, a single count tag, and one
alphabetically ordered color tag per garment.

### Colors

A color tag is only worth having when the color is really in the photo.
Two rules keep the made-up colors out.

The prompt asks for the color of a garment only when it is clearly
visible, and forbids guessing a color, inferring one from the garment
type, the culture or the occasion, and taking one from the surroundings
— colored light, a colored background or the color grading of the photo
does not make a garment that color. When the color is not clear, the
model tags the garment alone; a missing color is better than a wrong one.

The house rule of one color tag per garment is also enforced in the code.
A response that gives the same garment several colors — `red dress,
yellow dress, green dress` — is the model making up colors, so all but
the first one are dropped. The rule is applied to the caption as a whole,
so a re-tag also cleans the extra colors of the old caption.

The dropped tags are listed in the audit log, under `conflicting colors
(one color tag per garment)` for the response and `dropped (another color
for the same garment)` for the caption.

The colors of a multi-color garment are also sorted alphabetically in the
final tags — `red-black dress` becomes `black-red dress` — on every write,
like in the reference script. It is part of the tagging, not a separate
step to run.

### Dataset vocabulary

The dataset can carry a vocabulary, in the same format as the reference
tagging script:

- `.ignoretags` in the dataset root: the tags that are never added to a
  caption. The lines before the first `#foldername` header apply to every
  folder; each `#foldername` header starts a section for that folder.
- `.ignoretags` in a folder: the ignore tags of that folder only.
- `.basetags` in the dataset root and in a folder: the concept tags of the
  dataset. They are sent to the model as vocabulary, which keeps the
  terminology of a dataset consistent.

Click `Edit Dataset Vocabulary` to review and edit these files.

The dataset root is the directory that holds the project folders, which is
the directory the reference script is run in. When a project folder is
opened on its own, the app uses its parent directory as the dataset root
when that parent holds an `.ignoretags` file, so the vocabulary of the
whole dataset is found either way. Only the parent is looked at, so a
dataset of nested projects is not searched any deeper.

### Utilities

The `Utilities` pane generates the vocabulary of a dataset folder out of the
tags that the dataset already uses.

Pick the dataset folder in the dropdown, then use one of the two buttons:

- `Generate Ignore Tags`: opens the tags of the folder with a checkbox for
  each of them. The tags that you check are never added to a caption; they
  are written to the `.ignoretags` file of the dataset root, under the
  `#foldername` section.
- `Generate Base Tags`: opens the same list. The tags that you check become
  the concept vocabulary of the folder and are written to the `.basetags`
  file of the folder, one tag per row. They are sent to the model with every
  image, which keeps the terminology of a dataset consistent.

In both dialogs the tags are listed with the number of images they appear
in, most frequent first. Use the filter box to narrow the list down, and
`Select All` / `Select None` to check the tags that are shown. The trigger
word is never offered, and the tags that are already stored are shown
checked and cannot be unchecked.

The `Sort tags alphabetically` option lists the tags of all four dialogs
in alphabetical order instead. The option is remembered between the runs.

The pane also deletes the vocabulary of a dataset folder:

- `Delete Ignore Tags`: opens the ignore tags that the dataset currently
  has. The tags that you check are removed from the dataset.
- `Delete Base Tags`: opens the base tags of the project. The tags that
  you check are removed from the `.basetags` file of the folder.

Every ignore tag is shown with the place it comes from, using the same
names as the `--show-meta` output of the reference script:

| Source | What it is |
| --- | --- |
| `global` | the global block of the `.ignoretags` file of the dataset root, the tags before its first section. They are ignored by every project of the dataset. |
| `#foldername` | the section of that file for the project. A section header may name several projects, and the tags of that section are ignored by all of them. |
| `folder file` | the `.ignoretags` file of the folder. It is ignored by that project only. |

A tag that is in several places is listed once per place, so it can be
removed from one of them and kept in the others.

A tag of a section that other projects have too is removed from every
project that has it. The sections of a dataset are often copies of each
other, and removing the tag from one of them only would ask for the same
work in every other project. Such a tag shows the projects it is shared
with, and the projects it was removed from are named when the deletion is
done. A section header that names several projects stays one section: it
is edited, not split into a section per project.

The two dialogs use the same filter box and `Select All` / `Select None`
buttons as the generate dialogs.


## Advanced Image List Filtering

The basic functionality of filtering for images that contain a certain tag is
available by clicking on the tag in the `All Tags` pane.
In addition to this, you can construct more complex filters in
the `Filter Images` box at the top of the `Images` pane.

<details>
<summary>
Click here to see the full documentation for the filter syntax.
</summary>

### Filter criteria

These are the prefixes you can use to specify the filter criteria you want to
apply:

- `tag:`: Images that have the filter term as a tag
    - `tag:cat` will match images with the tag `cat`.
- `caption`: Images that contain the filter term in the caption
    - The caption is the list of tags as a single string, as it appears in the
      `.txt` file.
    - `caption:cat` will match images that have `cat` anywhere in the
      caption. For example, images with the tag `orange cat` or the
      tag `catastrophe`.
- `name`: Images that contain the filter term in the file name
    - `name:cat` will match images such as `cat-1.jpg` or `large_cat.png`.
- `path`: Images that contain the filter term in the full file path
    - `path:cat` will match images such as `C:\Users\cats\dog.jpg` or
      `/home/dogs/cat.jpg`.
- You can also use a filter term with no prefix to filter for images that
  contain the term in either the caption or the file path.
    - `cat` will match images containing `cat` in the caption or file path.

The following are prefixes for numeric filters. The operators `=` (`==` also
works), `!=`, `<`, `>`, `<=`, and `>=` are used to specify the type of
comparison.

- `tags`: Images that have the specified number of tags
    - `tags:=13` will match images that have exactly 13 tags.
    - `tags:!=7` will match images that do not have exactly 7 tags (images with
      less than 7 tags or more than 7 tags).
- `chars`: Images that have the specified number of characters in the caption
    - `chars:<100` will match images that have less than 100 characters in the
      caption.
    - `chars:>=30` will match images that have 30 or more characters in the
      caption.
- `tokens`: Images that have the specified number of tokens in the caption
    - `tokens:>75` will match images that have more than 75 tokens in the
      caption.
    - `tokens:<=50` will match images that have 50 or fewer tokens in the
      caption.

### Spaces and quotes

If the filter term contains spaces, you must enclose it in quotes (either
single or double quotes).
For example, to find images with the tag `orange cat`, you must
use `tag:"orange cat"` or `tag:'orange cat'`.
If you have both spaces and quotes in the filter term, you can escape the
quotes with backslashes.
For example, you can use `tag:"orange \"cat\""` for the tag `orange "cat"`.
An alternative is to use different types of quotes for the outer and inner
quotes, like so: `tag:'orange "cat"'`.

### Wildcards

You can use the `*` character as a wildcard to match any number of any
characters, and the `?` character to match any single character.
For example, `tag:*cat` will match images with tags like `orange cat`,
`large cat`, and `cat`.

### Combining filters

Logical operators can be used to combine multiple filters:

- `NOT`: Images that do not match the filter
    - `NOT tag:cat` will match images that do not have the tag `cat`.
- `AND`: Images that match both filters before and after the operator
    - `tag:cat AND tag:orange` will match images that have both the tag `cat`
      and the tag `orange`.
- `OR`: Images that match either filter before or after the operator
    - `tag:cat OR tag:dog` will match images that have either the tag `cat` or
      the tag `dog`, or both.

The lowercase versions of these operators will also work: `not`, `and`,
and `or`.

The operator precedence is `NOT` > `AND` > `OR`, so by default, `NOT` will be
evaluated first, then `AND`, then `OR`.
You can use parentheses to change this order.
For example, in `tag:cat AND (tag:orange OR tag:white)`, the `OR` will be
evaluated first, matching images that have the tag `cat` and either the
tag `orange` or the tag `white`.
You can nest parentheses and operators to create arbitrarily complex filters.
</details>

## Controls

- ⭐ Previous / next image: `Ctrl`+`Up` / `Down` (just `Up` / `Down` also works
  in some cases)
- Jump to the first untagged image: `Ctrl`+`J`
- Focus the `Filter Images` box: `Alt`+`F`
- Focus the `Add Tag` box: `Alt`+`A`
- Focus the `Image Tags` list: `Alt`+`I`
- Focus the `Search Tags` box: `Alt`+`S`
- Focus the `Start Tagging` button: `Alt`+`C`
- Search for text in all tags: `Ctrl`+`F`
- Zoom the image: `Ctrl`/`Cmd`+mouse wheel, pinch, or the toolbar
  (plain wheel scrolls, drag to pan)
- Reset the zoom to fit: `Ctrl`+`0` or double-click the image
- Zoom in / out: `Ctrl`+`+` / `Ctrl`+`-`
- Pan the zoomed image: `Alt`+arrow keys
- Toggle the image between original size and fit: middle click

 ### Images pane

- Sort the images: `Sort by` and the sort order box above the image list
- First / last image: `Home` / `End`
- Select multiple images: Hold `Ctrl` or `Shift` and click the images
- Select all images: `Ctrl`+`A`
- Invert selection: `Ctrl`+`I`
- Right-clicking on an image will bring up the context menu, which includes
  actions such as copying and pasting tags and moving or copying selected
  images to another directory.
- Dragging the selected images out of the list opens them in another
  application.

The top left corner of the large image holds an overlay with the name and
the size of every selected image. When the dataset is a git repository, it
also holds the tags that were added and removed in the caption file of the
image since the committed version, in green and in red.

Only the first six tags of a diff are shown. The rest is behind a `+N
more` link; clicking it shows the whole diff, and `show less` folds it
back.

### Image Tags pane

- Add a tag: Type the tag into the `Add Tag` box and press `Enter`
- ⭐ Add the first tag suggested by autocomplete: `Ctrl`+`Enter`
- Add a tag to multiple images: Select the images in the image list add
  the tag
- Delete a tag: Select the tag and press `Delete`
- Rename a tag: Double-click the tag, or select the tag and press `F2`
- Reorder tags: Drag and drop the tags
- Select multiple tags: Hold `Ctrl` or `Shift` and click the tags

### All Tags pane

- Show all images containing a tag: Select the tag (When `Tag click action` is
  set to `Filter images for tag`)
- Add a tag to selected images: Click the tag (When `Tag click action` is set
  to `Add tag to selected images`)
- Delete all instances of a tag: Select the tag and press `Delete`
- Rename all instances of a tag: Double-click the tag, or select the tag and
  press `F2`

The `Edit` menu contains additional features for batch tag operations, such as
`Search in Tags` (`Ctrl`+`F`), which highlights the text in every tag list and
adds a `search:` clause to the image filter, `Find and Replace` (`Ctrl`+`R`)
and `Batch Reorder Tags` (`Ctrl`+`B`).
